import unittest

from app.web.chunking import build_web_chunks
from app.web.extract import page_from_html
from app.web.guard import ensure_public_url

ARTICLE = """
<html><head>
<link rel="canonical" href="https://example.com/rag" />
<title>RAG</title>
</head><body>
<nav class="nav">首页 | 登录 | 注册</nav>
<article>
<h1>RAG 技术介绍</h1>
<section>
<h2>什么是 RAG</h2>
<p>RAG 是一种检索增强生成技术。它结合外部知识库和大语言模型，用来回答知识库里的问题。</p>
<ul><li>先检索相关片段</li><li>再把片段交给模型</li></ul>
<p>详见 <a href="https://example.com/vector">向量数据库</a></p>
</section>
<section>
<h2>工作原理</h2>
<p>首先对文档进行向量化。然后根据用户问题检索相关内容。最后把检索结果交给模型生成回答。</p>
</section>
</article>
<footer>联系我们 | 关于我们 | 版权信息</footer>
</body></html>
"""

LONG = """
<html><body><article>
<h1>说明</h1>
<h2>细节</h2>
<p>第一句介绍检索增强生成。第二句说明向量数据库保存片段。第三句说明模型只根据检索结果回答。第四句补充来源要保留网址。第五句说明内容变化后才重新入库。第六句保留标题路径。</p>
</article></body></html>
"""

PLAIN = """
<html><body><article>
<p>机器学习是一种从样本中学习规律的方法，常用于分类和预测任务，需要标注数据。</p>
<p>机器学习模型通过训练数据调整参数，再在新样本上给出预测结果。</p>
<p>今天海边的天气温暖，适合散步，晚风很轻，潮水退到了礁石外面。</p>
</article></body></html>
"""


NESTED = """
<html><body>
<nav>首页 | 登录</nav>
<div class="contWrap">
  <div class="newsDHead"><h1>计算机科学与技术专业就业方向</h1><p>时间: 2026-04-21</p></div>
  <div class="txt">
    <h4>最新岗位全景图</h4>
    <p>这是一段足够长的引言，用来说明计算机专业的就业方向非常广，不能只看岗位名称。</p>
    <h5>一、软件开发类</h5>
    <p>软件开发是计算机专业最传统、也是需求量最大的就业方向，岗位覆盖前后端和移动端。</p>
    <h5>二、人工智能与算法类</h5>
    <p>人工智能与算法方向薪资更高，但通常要求更扎实的数学基础和项目经验。</p>
  </div>
</div>
</body></html>
"""


class WebChunkTests(unittest.TestCase):
    def test_heading_path_and_links(self):
        page = page_from_html(ARTICLE, "https://example.com/rag?utm=1")
        self.assertEqual(page.canonical_url, "https://example.com/rag")
        self.assertEqual(page.title, "RAG 技术介绍")
        self.assertNotIn("登录", "\n".join(element.text for element in page.elements))
        chunks = build_web_chunks(page, 700, 100)
        sections = {chunk["section"] for chunk in chunks}
        self.assertIn("RAG 技术介绍 / 什么是 RAG", sections)
        self.assertIn("RAG 技术介绍 / 工作原理", sections)
        linked = next(chunk for chunk in chunks if chunk["section"] == "RAG 技术介绍 / 什么是 RAG")
        self.assertTrue(any(link["href"] == "https://example.com/vector" for link in linked["links"]))
        self.assertIn("先检索相关片段", linked["body"])
        self.assertNotIn("工作原理", linked["body"])

    def test_long_section_splits_on_sentences(self):
        page = page_from_html(LONG, "https://example.com/long")
        chunks = build_web_chunks(page, 40, 0)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(chunk["section"] == "说明 / 细节" for chunk in chunks))
        self.assertTrue(all("。" in chunk["body"] or chunk["body"].endswith("。") or len(chunk["body"]) <= 40 for chunk in chunks))

    def test_unstructured_page_breaks_topics(self):
        page = page_from_html(PLAIN, "https://example.com/plain")
        chunks = build_web_chunks(page, 700, 100)
        bodies = [chunk["body"] for chunk in chunks]
        self.assertTrue(any("机器学习" in body and "海边" not in body for body in bodies))
        self.assertTrue(any("海边" in body and "机器学习" not in body for body in bodies))

    def test_keeps_lower_level_headings(self):
        page = page_from_html(NESTED, "https://example.com/jobs")
        sections = {element.text for element in page.elements if element.type == "heading"}
        self.assertIn("一、软件开发类", sections)
        self.assertIn("二、人工智能与算法类", sections)
        chunks = build_web_chunks(page, 700, 100)
        self.assertTrue(any(chunk["section"] and chunk["section"].endswith("一、软件开发类") for chunk in chunks))
        self.assertTrue(any("人工智能" in (chunk["section"] or "") for chunk in chunks))
        self.assertNotIn("登录", "\n".join(element.text for element in page.elements))

    def test_blocks_private_targets(self):
        for url in ("http://127.0.0.1/admin", "http://10.1.2.3/", "http://169.254.169.254/", "file:///C:/secrets"):
            with self.assertRaises(ValueError):
                ensure_public_url(url)


if __name__ == "__main__":
    unittest.main()
