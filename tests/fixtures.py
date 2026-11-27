"""Minimal recorded-shape API responses used by the offline tests."""

PUBMED_ESEARCH = {"esearchresult": {"idlist": ["111", "222"]}}

PUBMED_EFETCH = """<?xml version="1.0"?>
<PubmedArticleSet>
 <PubmedArticle>
  <MedlineCitation>
   <PMID>111</PMID>
   <Article>
    <Journal><JournalIssue><PubDate><Year>2022</Year><Month>Mar</Month></PubDate></JournalIssue>
      <Title>International Journal of Pharmaceutics</Title></Journal>
    <ArticleTitle>Ascorbic acid nanoemulsion improves skin permeation: a randomized trial.</ArticleTitle>
    <Abstract>
     <AbstractText Label="BACKGROUND">Vitamin C is unstable in topical products.</AbstractText>
     <AbstractText Label="RESULTS">The nanoemulsion increased skin permeation of ascorbic acid 2.1-fold (p&lt;0.01). Stability improved at 25 C.</AbstractText>
    </Abstract>
    <AuthorList><Author><LastName>Sharma</LastName><Initials>A</Initials></Author></AuthorList>
    <PublicationTypeList><PublicationType>Journal Article</PublicationType>
      <PublicationType>Randomized Controlled Trial</PublicationType></PublicationTypeList>
   </Article>
  </MedlineCitation>
  <PubmedData><ArticleIdList>
    <ArticleId IdType="pubmed">111</ArticleId><ArticleId IdType="doi">10.1000/ABC.111</ArticleId>
    <ArticleId IdType="pmc">PMC999</ArticleId></ArticleIdList></PubmedData>
 </PubmedArticle>
 <PubmedArticle>
  <MedlineCitation>
   <PMID>222</PMID>
   <Article>
    <Journal><JournalIssue><PubDate><MedlineDate>2019 Jan-Feb</MedlineDate></PubDate></JournalIssue>
      <Title>Cosmetics</Title></Journal>
    <ArticleTitle>No benefit of vitamin C nanoparticles on dermal delivery</ArticleTitle>
    <Abstract><AbstractText>Vitamin C nanoparticles showed no significant difference in dermal delivery versus a conventional serum.</AbstractText></Abstract>
    <PublicationTypeList><PublicationType>Journal Article</PublicationType>
      <PublicationType>Retracted Publication</PublicationType></PublicationTypeList>
   </Article>
  </MedlineCitation>
  <PubmedData><ArticleIdList><ArticleId IdType="doi">10.1000/xyz.222</ArticleId></ArticleIdList></PubmedData>
 </PubmedArticle>
</PubmedArticleSet>"""

OPENALEX_WORKS = {"results": [
    {   # same paper as PMID 111 (DOI differs only in case/prefix) -> must merge
        "id": "https://openalex.org/W1", "doi": "https://doi.org/10.1000/abc.111",
        "display_name": "Ascorbic acid nanoemulsion improves skin permeation: a randomized trial",
        "publication_year": 2022, "publication_date": "2022-03-01",
        "primary_location": {"landing_page_url": "https://example.org/a", "source": {"display_name": "Int J Pharm"}},
        "authorships": [{"author": {"display_name": "A. Sharma"}}, {"author": {"display_name": "B. Rao"}}],
        "cited_by_count": 40, "open_access": {"is_oa": True}, "best_oa_location": {"pdf_url": "https://example.org/a.pdf"},
        "abstract_inverted_index": {"Vitamin": [0], "C": [1], "works": [2]}, "type": "article", "is_retracted": False,
        "ids": {"pmid": "https://pubmed.ncbi.nlm.nih.gov/111"},
    },
    {
        "id": "https://openalex.org/W2", "doi": "https://doi.org/10.1000/rev.333",
        "display_name": "Nanocarriers for topical vitamin C: a systematic review",
        "publication_year": 2024, "primary_location": {"source": {"display_name": "Pharmaceutics"}},
        "authorships": [], "cited_by_count": 12, "open_access": {"is_oa": False}, "best_oa_location": None,
        "abstract_inverted_index": {"We": [0], "reviewed": [1], "vitamin": [2], "C": [3], "nanoemulsion": [4], "studies.": [5]},
        "type": "review", "is_retracted": False, "ids": {},
    },
]}

EUROPEPMC_SEARCH = {"resultList": {"result": [
    {"id": "PPR1", "source": "PPR", "doi": "10.1101/2025.01.01.000001",
     "title": "Vitamin C nanoemulsion stability preprint", "authorString": "Kumar M, Singh R.",
     "pubYear": "2025", "abstractText": "<h4>Aim</h4>We tested vitamin C nanoemulsion stability.",
     "isOpenAccess": "N", "citedByCount": 0, "pubTypeList": {"pubType": ["Preprint"]}},
]}}

ARXIV_FEED = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
 <entry>
  <id>http://arxiv.org/abs/2401.00001v1</id>
  <published>2024-01-02T00:00:00Z</published>
  <title>Simulating vitamin C
   nanoemulsion droplets</title>
  <summary>Molecular dynamics of vitamin C in nanoemulsion droplets.</summary>
  <author><name>X Li</name></author>
  <arxiv:primary_category term="physics.chem-ph"/>
  <link title="pdf" href="http://arxiv.org/pdf/2401.00001v1" type="application/pdf"/>
 </entry>
</feed>"""

JATS = """<article><front><article-meta><abstract><p>Short abstract.</p></abstract></article-meta></front>
<body>
 <sec><title>1. Introduction</title><p>Intro text.</p></sec>
 <sec><title>Materials and Methods</title><p>We used HPLC.</p><sec><title>Statistics</title><p>ANOVA.</p></sec></sec>
 <sec><title>Results and Discussion</title><p>It worked.</p></sec>
 <sec><title>Conclusions</title><p>Done.</p></sec>
</body></article>"""
