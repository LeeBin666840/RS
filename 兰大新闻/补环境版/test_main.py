"""Offline behavior checks; the live run is verified separately."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import requests

from main import FetchError, fetch_article, is_challenge, parse_article


class ClientTests(unittest.TestCase):
    def test_extracts_article_and_resolves_image_links(self):
        article = parse_article(
            '<h1>新闻标题</h1><div id="vsb_content"><p>正文一</p>'
            '<p>正文二</p><script>do_not_export()</script>'
            '<img src="/images/a.jpg" alt="现场"></div>',
            'https://news.lzu.edu.cn/info/1/2.htm',
        )
        self.assertEqual(article['text'], '正文一\n正文二')
        self.assertEqual(article['images'][0]['url'], 'https://news.lzu.edu.cn/images/a.jpg')

    def test_blank_and_challenge_pages_are_not_articles(self):
        for html in ['<body></body>', '<h1>校验中</h1>', '<h1>标题</h1><div id="vsb_content"></div>']:
            with self.subTest(html=html), self.assertRaises(FetchError):
                parse_article(html, 'https://news.lzu.edu.cn/')

    def test_only_recognizes_challenge_status_with_signature(self):
        response = requests.Response()
        response.status_code = 412
        response._content = b"<script>$_ts={}</script>"
        self.assertTrue(is_challenge(response))
        response._content = b"unrelated precondition failure"
        self.assertFalse(is_challenge(response))

    def test_http_failure_is_recorded_without_overwriting_prior_article(self):
        response = requests.Response()
        response.status_code = 400
        response.url = 'https://news.lzu.edu.cn/info/1052/1195455.htm'
        response._content = b'<body></body>'
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            previous = output / 'article.json'
            previous.write_text('previous successful result', encoding='utf-8')
            with patch('main.requests.Session.get', return_value=response):
                with self.assertRaises(FetchError):
                    fetch_article(response.url, output)
            import json
            report = json.loads((output / 'run.json').read_text(encoding='utf-8'))
            self.assertFalse(report['success'])
            self.assertEqual(report['responses'][-1]['status'], 400)
            self.assertEqual(previous.read_text(encoding='utf-8'), 'previous successful result')


if __name__ == '__main__':
    unittest.main()
