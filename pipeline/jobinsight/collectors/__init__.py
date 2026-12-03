from jobinsight.collectors.api_sources import (
    ArbeitnowCollector,
    JobicyCollector,
    RemotiveCollector,
)
from jobinsight.collectors.france_travail import FranceTravailCollector
from jobinsight.collectors.linkedin_jsearch import LinkedInJSearchCollector
from jobinsight.collectors.pythonorg_scraper import PythonOrgScraper
from jobinsight.collectors.wttj_sitemap import WelcomeToTheJungleSitemap

#: registre des sources – ajouter une source = ajouter une classe ici (architecture modulaire)
COLLECTORS = {
    c.name: c
    for c in (
        ArbeitnowCollector,
        JobicyCollector,
        RemotiveCollector,
        PythonOrgScraper,
        WelcomeToTheJungleSitemap,
        FranceTravailCollector,
        LinkedInJSearchCollector,
    )
}

__all__ = ["COLLECTORS"]
