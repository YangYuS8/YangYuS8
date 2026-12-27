from datetime import datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

import sync

START = datetime(2032, 1, 1, tzinfo=sync.CST)
END = START + timedelta(days=1)
ME = {"login": sync.LOGIN}
OWN = dict(id="A", owner=ME, visibility="PUBLIC", primaryLanguage={"name": "C#"})
STAR = dict(OWN, isFork=False, stargazerCount=2)
PR = dict(id="p1", merged=True, mergedAt="2031-12-31T16:00:00Z", author=ME, repository=OWN)


def page(nodes, total=None, cursor=None, repos=False):
    fields = dict(nodes=nodes, pageInfo=dict(hasNextPage=cursor is not None, endCursor=cursor))
    n = len(nodes) if total is None else total
    if repos:
        return dict(user=dict(repositories=dict(totalCount=n, **fields)))
    return dict(search=dict(issueCount=n, **fields))


class SyncTests(unittest.TestCase):
    def test_beijing_midnight(self):
        self.assertEqual(sync.period(datetime.fromisoformat("2031-12-31T16:00:00+00:00")),
                         (START, START))
        self.assertEqual(sync.period(START - sync.SECOND)[1].day, 31)
        self.assertIn("2031-12-31T16:00:00Z..2032-01-01T15:59:59Z", sync.search(START, END))
        self.assertIn("-author:app/copilot-swe-agent", sync.search(START, END))
        self.assertEqual(sync.pulls(START, START), {})

    @patch("sync.request")
    def test_pagination_author_ownership_and_archived_stars(self, api):
        away = dict(OWN, id="B", owner={"login": "org"}, primaryLanguage=None)
        api.side_effect = [
            page([STAR], 2, "r", True),
            page([dict(STAR, id="C", isArchived=True)], 2, repos=True),
            page([PR, dict(PR, id="bot", author={"login": "copilot-swe-agent"})], 4, "p"),
            page([dict(PR, id="p2", repository=away, mergedAt="2032-01-01T15:59:59Z"),
                  dict(PR, id="p3")], 4)]
        data = sync.collect(START, END)
        self.assertEqual((data["pulls"], data["repositories"], data["stars"]), (3, 2, 4))
        self.assertEqual(data["rows"], [["C#", "oo"], ["", "x"]])
        self.assertEqual(api.call_args_list[1].kwargs["after"], "r")
        self.assertEqual(api.call_args.kwargs["after"], "p")

    @patch("sync.request")
    def test_bad_pages(self, api):
        for responses in ([page([PR], 2)], [page([PR, PR])], [page([], 1, "x")],
                          [page([PR], 2, "p"), page([], 1)], [page([PR], 1000), page([]), page([])]):
            api.side_effect = responses
            with self.assertRaises(ValueError):
                sync.pulls(START, END)

    @patch("sync.request")
    def test_limit(self, api):
        nodes = [dict(id=i) for i in range(1, 1001)]
        api.side_effect = [page(nodes[:100], 1000, "a")] + [
            page(nodes[i:i+100], 500, str(i) if i % 500 != 400 else None)
            for i in range(0, 1000, 100)]
        self.assertEqual(len(sync.window(START, END)), 1000)
        self.assertIn("03:59:59Z", api.call_args_list[1].kwargs["q"])
        self.assertIn("04:00:00Z", api.call_args.kwargs["q"])

    @patch("sync.request")
    def test_invalid_metadata(self, api):
        for pr in (dict(PR, merged=False), dict(PR, mergedAt=END.isoformat()),
                   dict(PR, repository=dict(OWN, visibility="PRIVATE"))):
            api.return_value = page([pr])
            with self.assertRaises(ValueError):
                sync.pulls(START, END)
        for repo in (dict(STAR, isFork=True), dict(STAR, stargazerCount=None)):
            api.return_value = page([repo], repos=True)
            with self.assertRaises(ValueError):
                sync.collect(START, END)

    @patch("sync.request")
    def test_snapshots(self, api):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "assets").mkdir()

            def files():
                return {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}

            stars = page([STAR], repos=True)
            api.side_effect = [stars, stars, page([])]
            sync.generate(START, root)
            self.assertIn("No complete day", (root / "README.md").read_text(encoding="utf8"))
            self.assertIn("尚无完整统计日", (root / "README.zh-CN.md").read_text(encoding="utf8"))
            sync.generate(END, root)
            self.assertIn("No merged public PRs", (root / "README.md").read_text(encoding="utf8"))
            self.assertIn("暂无", (root / "README.zh-CN.md").read_text(encoding="utf8"))
            for i in range(2):
                api.side_effect = [stars, page([PR])]
                sync.generate(END + timedelta(days=i), root)
                if i == 0:
                    expected = files()
                self.assertEqual(expected, files())
            for responses, error in [([TimeoutError()], TimeoutError),
                                     ([stars, page([])], ValueError),
                                     ([stars, page([PR], 2)], ValueError),
                                     ([page([], repos=True)], ValueError)]:
                api.side_effect = responses
                with self.assertRaises(error):
                    sync.generate(END, root)
                self.assertEqual(expected, files())
            api.side_effect = [stars]
            sync.generate(START.replace(year=2033), root)
            state = json.loads((root / "assets/data.json").read_bytes())
            self.assertEqual((state["year"], state["pulls"]), (2033, 0))

    @patch("sync.request")
    def test_english_default_and_translations_track_updates(self, api):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "assets").mkdir()
            for count in (1, 2):
                api.side_effect = [
                    page([dict(STAR, stargazerCount=count + 3)], repos=True),
                    page([dict(PR, id=f"p{i}") for i in range(count)])]
                sync.generate(START + timedelta(days=count), root)
                en = (root / "README.md").read_text(encoding="utf8")
                zh = (root / "README.zh-CN.md").read_text(encoding="utf8")
                self.assertEqual(en, (root / "README.en.md").read_text(encoding="utf8"))
                self.assertIn("[中文](README.zh-CN.md)", en)
                self.assertIn("[English](README.md)", zh)
                self.assertIn(f"PRs merged {count}", en)
                self.assertIn(f"已合并 PR {count}", zh)
                self.assertIn(f"Stars received {count + 3}", en)
                self.assertIn(f"累计获星 {count + 3}", zh)
                self.assertEqual(en.split("[GitHub PRs](")[1].split(")")[0],
                                 zh.split("[GitHub PR](")[1].split(")")[0])
                for lang, doc in (("en", en), ("zh", zh)):
                    for suffix in ("", "-dark", "-small", "-small-dark"):
                        path = f"assets/{lang}{suffix}.svg"
                        self.assertIn(path, doc)
                        self.assertEqual(len(ElementTree.parse(root / path).findall("{*}rect")), count)

    def test_marks_and_escaping(self):
        data = dict(pulls=501, repositories=2, stars=4, sources=1,
                    rows=[['<x&"y>', "ox" * 250], ["", "x"]])
        for name, content in sync.render(data, START, END, "https://github.com").items():
            self.assertNotIn('<x&"y>', content)
            if name.endswith(".svg"):
                tree = ElementTree.fromstring(content)
                self.assertEqual(len(tree.findall("{*}rect")), 501)
