import unittest

import openalex_leads as ol

PUBMED_XML = b"""<?xml version="1.0"?>
<PubmedArticleSet>
 <PubmedArticle><MedlineCitation><PMID>123</PMID><Article><AuthorList>
  <Author><LastName>Kong</LastName><ForeName>Xiangqing</ForeName>
   <AffiliationInfo><Affiliation>Dept. of Cardiology, Nanjing. Electronic address: kongxq@njmu.edu.cn.</Affiliation></AffiliationInfo></Author>
  <Author><LastName>Zou</LastName><ForeName>Chao-Chun</ForeName>
   <AffiliationInfo><Affiliation>Hangzhou, China. zcc14@zju.edu.cn; ZCC14@zju.edu.cn</Affiliation></AffiliationInfo></Author>
  <Author><LastName>Li</LastName><ForeName>Wei</ForeName>
   <AffiliationInfo><Affiliation>Beijing, China.</Affiliation></AffiliationInfo></Author>
 </AuthorList></Article></MedlineCitation></PubmedArticle>
</PubmedArticleSet>"""


def authorship(name, position, corresponding, country="CN", inst="Peking University"):
    return {
        "author": {"id": f"https://openalex.org/A{abs(hash(name)) % 10**9:09d}", "display_name": name},
        "author_position": position,
        "is_corresponding": corresponding,
        "raw_author_name": name,
        "institutions": [{"display_name": inst, "country_code": country}],
    }


class Helpers(unittest.TestCase):
    def test_email_type(self):
        self.assertEqual(ol.email_type("a@pku.edu.cn"), "institutional")
        self.assertEqual(ol.email_type("a@ioz.ac.cn"), "institutional")
        self.assertEqual(ol.email_type("18262636176@163.com"), "personal")
        self.assertEqual(ol.email_type("a@hospital.com"), "other")

    def test_extract_emails_strips_trailing_dot_and_dedupes(self):
        self.assertEqual(ol.extract_emails("Contact: x.y@zju.edu.cn. or X.Y@zju.edu.cn"), ["x.y@zju.edu.cn"])
        self.assertEqual(ol.extract_emails(None), [])

    def test_names_match_either_order_and_hyphens(self):
        self.assertTrue(ol.names_match("Xiangqing Kong", "", "Kong", "Xiangqing"))
        self.assertTrue(ol.names_match("Kong Xiangqing", "", "Kong", "Xiangqing"))
        self.assertTrue(ol.names_match("Chao-Chun Zou", "", "Zou", "Chao-Chun"))
        self.assertFalse(ol.names_match("Wei Li", "", "Li", "Wen"))
        self.assertFalse(ol.names_match("Wei Li", "", "Li", ""))

    def test_pick_prefers_cn_corresponding(self):
        auths = [
            authorship("A One", "first", False),
            authorship("B Two", "middle", True, country="US", inst="MIT"),
            authorship("C Three", "last", True),
        ]
        picked = ol.pick_lead_authors(auths)
        self.assertEqual([(a["author"]["display_name"], r) for a, r in picked], [("C Three", "corresponding")])

    def test_pick_falls_back_to_cn_last_author(self):
        auths = [authorship("A One", "first", False), authorship("C Three", "last", False)]
        self.assertEqual(ol.pick_lead_authors(auths)[0][1], "last author (inferred)")

    def test_pick_skips_papers_without_cn_lead(self):
        auths = [authorship("A One", "first", False), authorship("Z Last", "last", False, country="DE", inst="TUM")]
        self.assertEqual(ol.pick_lead_authors(auths), [])


class PubMed(unittest.TestCase):
    def setUp(self):
        self.pm = ol.parse_pubmed(PUBMED_XML)

    def test_parse(self):
        self.assertEqual(len(self.pm["123"]), 3)
        self.assertEqual(self.pm["123"][1]["emails"], ["zcc14@zju.edu.cn"])

    def test_find_email_only_for_matching_author(self):
        self.assertEqual(ol.find_email("Xiangqing Kong", "", self.pm["123"]), ("kongxq@njmu.edu.cn", "Kong"))
        self.assertEqual(ol.find_email("Wei Li", "", self.pm["123"]), ("", "Li"))
        self.assertEqual(ol.find_email("Ming Zhao", "", self.pm["123"]), ("", ""))

    def test_work_to_leads_row(self):
        work = {
            "id": "https://openalex.org/W1",
            "doi": "https://doi.org/10.1/abc",
            "title": " A trial ",
            "publication_date": "2026-11-01",
            "ids": {"pmid": "https://pubmed.ncbi.nlm.nih.gov/123"},
            "primary_location": {"source": {"display_name": "Heart", "host_organization_name": "Elsevier BV"}},
            "primary_topic": {"display_name": "Heart failure", "field": {"display_name": "Medicine"}},
            "authorships": [authorship("Xiangqing Kong", "last", True, inst="Jiangsu Province Hospital")],
        }
        [row] = ol.work_to_leads(work, self.pm, "2026-12-07")
        self.assertEqual(row["email"], "kongxq@njmu.edu.cn")
        self.assertEqual(row["email_type"], "institutional")
        self.assertEqual(row["surname"], "Kong")
        self.assertEqual(row["paper_title"], "A trial")
        self.assertEqual(row["doi"], "10.1/abc")
        self.assertEqual(row["pmid"], "123")
        self.assertEqual(set(row), set(ol.CSV_FIELDS))


class Filter(unittest.TestCase):
    def args(self, **kw):
        base = dict(type="article", publishers="european", field=None, search=None, include_no_email=False)
        base.update(kw)
        return type("A", (), base)

    def test_default_filter(self):
        f = ol.build_filter(self.args(), "2026-10-01", "2026-12-01")
        self.assertIn("publisher_lineage:P4310320990|", f)
        self.assertIn("has_pmid:true", f)

    def test_preprints_ignore_publishers(self):
        f = ol.build_filter(self.args(type="preprint", include_no_email=True, field=["25"]), "2026-10-01", "2026-12-01")
        self.assertNotIn("publisher_lineage", f)
        self.assertNotIn("has_pmid", f)
        self.assertIn("primary_topic.field.id:fields/25", f)


if __name__ == "__main__":
    unittest.main()
