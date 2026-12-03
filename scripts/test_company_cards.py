"""Run: python3 -m unittest discover -s scripts -p 'test_*.py'"""
import copy
import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('cards_from_db', ROOT / 'scripts' / 'company-cards-from-db.py')
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)

CO = {'company_id': 'co_test', 'name': 'Testfirma Oy', 'country': 'FI', 'reviewed': '2026-11-23',
      'claims': [{'ref': 'b4:legal_name', 'path': '/identity/legal_name', 'value': 'Testfirma Oy'},
                 {'ref': 'b4:regno', 'path': '/identity/registration_number', 'value': {'scheme': 'FI_YTUNNUS', 'value': '1234567-8'}},
                 {'ref': 'b4:city', 'path': '/identity/city', 'value': 'TAMPERE'},
                 {'ref': 'b4:prog1', 'path': '/programmes/-', 'value': {'kind': 'edf_grant', 'ref': '101000001', 'date': '2025-01-01',
                  'counterpart': 'European Commission, European Defence Fund (EDF) EDF-2024-RA', 'defence_buyer': True,
                  'url': 'https://ec.europa.eu/x/101000001/EDF'}},
                 {'ref': 'b4:level', 'path': '/classification/defence_level', 'value': {'level': 'L3', 'confidence': 'verified', 'rule': 'R03'}},
                 {'ref': 'b4:empty', 'path': '/gaps', 'value': {}}],
      'sources': [{'ref': 'b4:reg', 'title': 'PRH register', 'url': 'https://avoindata.prh.fi/x', 'kind': 'government_register'},
                  {'ref': 'b4:ev:1', 'title': 'EDF project 101000001', 'url': 'https://ec.europa.eu/x/101000001/EDF', 'kind': 'eu_programme_record'}]}


class CardsFromDb(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / 'atlas').mkdir()
        for f in ('company-profiles-v1.json', 'companies-directory-v1.json', 'company-country-groups.geojson', 'notion-research-map.geojson'):
            shutil.copy(ROOT / 'atlas' / f, self.root / 'atlas' / f)

    def tearDown(self):
        shutil.rmtree(self.root)

    def test_new_company_gets_catalogue_record_and_profile(self):
        before = json.loads((self.root / 'atlas/company-profiles-v1.json').read_text())['profiles']
        out = M.apply([copy.deepcopy(CO)], self.root)
        self.assertEqual(out['profiles_added'], ['FI Testfirma Oy'])
        self.assertEqual(out['catalogue_added'], ['Testfirma Oy'])
        prof = json.loads((self.root / 'atlas/company-profiles-v1.json').read_text())['profiles']
        self.assertEqual(len(prof), len(before) + 1)
        self.assertEqual({k: v for k, v in prof.items() if k in before}, before)  # nothing else changed
        self.assertIn('Testfirma Oy is a Finnish company', prof['testfirma-oy']['about']['overview'])
        self.assertEqual(M.apply([copy.deepcopy(CO)], self.root)['profiles_added'], [])  # second run: no change

    def test_published_profile_is_never_replaced(self):
        prof = json.loads((self.root / 'atlas/company-profiles-v1.json').read_text())['profiles']
        co = copy.deepcopy(CO)
        co.update(name='Patria Oyj', company_id='co_other')
        before = prof.get('patria-oyj')
        out = M.apply([co], self.root)
        self.assertEqual(out['profiles_added'], [])
        self.assertEqual(json.loads((self.root / 'atlas/company-profiles-v1.json').read_text())['profiles'].get('patria-oyj'), before)

    def test_changed_claims_rebuild_a_builder_profile(self):  # owner 23.11.2026, EDF project details
        first = M.apply([copy.deepcopy(CO)], self.root)
        self.assertEqual(len(first['profiles_added']), 1)
        co = copy.deepcopy(CO)
        prog = next(c for c in co['claims'] if c['ref'].startswith('b4:prog'))
        if prog['value'].get('kind') == 'edf_grant':
            prog['value']['edf'] = {'acronym': 'TESTA', 'title': 'Test project', 'role': 'coordinator', 'company_eu': 1500000.0,
                                    'eu_total': 9000000.0, 'partners': 12, 'start': '2025-01-01', 'end': '2027-12-31',
                                    'status': 'Ongoing', 'url': 'https://example.org/p'}
        else:
            prog['value']['note'] = 'changed'
        out = M.apply([co], self.root)
        self.assertEqual(len(out['profiles_updated']), 1)
        self.assertEqual(M.apply([co], self.root)['profiles_updated'], [])  # same claims again: no rebuild

    def test_companies_from_the_news_get_a_marked_catalogue_record(self):  # owner 23.11.2026
        # made-up names: the test runs on a copy of the live catalogue, which real news companies reach too
        # (23.11.2026 a publication part with Rocket Lab and Saronic stopped on this test)
        news = [{'name': 'Testnews Rocketworks', 'country': 'US'}, {'name': 'Testnews Seadrones', 'country': ''},
                {'name': 'TESTNEWS ROCKETWORKS', 'country': 'US'}]
        out = M.apply([], self.root, news)
        self.assertEqual(out['news_added'], ['US Testnews Rocketworks', '-- Testnews Seadrones'])
        rows = json.loads((self.root / 'atlas/companies-directory-v1.json').read_text())['companies']
        rec = [r for r in rows if r['name'] == 'Testnews Seadrones'][0]
        self.assertEqual((rec['status'], rec['country'], rec['city']), ('from_news', None, None))
        self.assertEqual(M.apply([], self.root, news)['news_added'], [])  # second run: no duplicates

    def test_level_l2_card(self):  # FIELD R02, first L2 card 01.12.2026
        co = copy.deepcopy(CO)
        for c in co['claims']:
            if c['ref'] == 'b4:level':
                c['value'] = {'level': 'L2', 'confidence': 'supported', 'rule': 'R02'}
        self.assertEqual(M.apply([co], self.root)['profiles_added'], ['FI Testfirma Oy'])
        prof = json.loads((self.root / 'atlas/company-profiles-v1.json').read_text())['profiles']['testfirma-oy']
        self.assertEqual(prof['attributes'], ['Defence L2'])

    def test_one_bad_card_does_not_stop_the_others(self):  # 01.12.2026: one card failed whole dispatch parts
        bad = copy.deepcopy(CO)
        bad.update(name='Badfirma Oy', company_id='co_bad')
        for c in bad['claims']:
            if c['ref'] == 'b4:level':
                c['value'] = {'level': 'L9', 'confidence': 'supported', 'rule': 'R99'}
        before = (self.root / 'atlas/companies-directory-v1.json').read_text()
        out = M.apply([bad, copy.deepcopy(CO)], self.root)
        self.assertEqual(out['profiles_added'], ['FI Testfirma Oy'])
        self.assertEqual([s[0] for s in out['skipped']], ['Badfirma Oy'])
        self.assertTrue(out['skipped'][0][1].startswith('card not built: AssertionError'))
        self.assertNotIn('Badfirma', (self.root / 'atlas/companies-directory-v1.json').read_text())
        self.assertNotIn('Badfirma', before)

    def test_incomplete_or_unplaceable_is_skipped(self):
        co = copy.deepcopy(CO)
        co['claims'] = [c for c in co['claims'] if c['ref'] != 'b4:level']
        self.assertEqual(M.apply([co], self.root)['skipped'], [('Testfirma Oy', 'incomplete claims')])
        co = copy.deepcopy(CO)
        co['country'] = None
        self.assertEqual(M.apply([co], self.root)['skipped'], [('Testfirma Oy', 'no catalogue page and no country to add one')])

    def test_card_without_city_or_map_group_is_published(self):  # 03.12.2026: ~100 cards never reached the site
        groups = json.loads((self.root / 'atlas/company-country-groups.geojson').read_text())
        co = copy.deepcopy(CO)
        co.update(name='Testfirma OU', country='EE', company_id='co_ee')
        co['claims'] = [c for c in co['claims'] if c['ref'] != 'b4:city']
        out = M.apply([co], self.root)
        self.assertEqual(out['profiles_added'], ['EE Testfirma OU'])
        rows = json.loads((self.root / 'atlas/companies-directory-v1.json').read_text())['companies']
        self.assertEqual([r['city'] for r in rows if r['name'] == 'Testfirma OU'], [None])
        self.assertEqual(json.loads((self.root / 'atlas/company-country-groups.geojson').read_text()), groups)  # no map count
        ua = copy.deepcopy(CO)
        ua.update(name='Testbrand', country='UA', company_id='co_ua')  # Ukraine: a city is never published
        M.apply([ua], self.root)
        rows = json.loads((self.root / 'atlas/companies-directory-v1.json').read_text())['companies']
        self.assertEqual([r['city'] for r in rows if r['name'] == 'Testbrand'], [None])
        prof = json.loads((self.root / 'atlas/company-profiles-v1.json').read_text())['profiles']['testbrand']
        self.assertNotIn('Tampere', json.dumps(prof, ensure_ascii=False))

    def test_page_v2_figures_network_sources(self):  # EXP-035
        co = copy.deepcopy(CO)
        co['claims'][3]['value']['edf'] = {
            'acronym': 'ALPHA', 'title': 'Alpha project', 'status': 'Ongoing', 'role': 'coordinator', 'company_eu': 2.5e6, 'eu_total': 9e6,
            'partners': 3, 'start': '2025-01-01', 'end': '2027-12-31', 'url': 'https://ec.europa.eu/x/101000001/EDF',
            'participants': [{'name': 'TESTFIRMA SWEDEN AB', 'country': 'SE', 'kind': 'company', 'role': 'participant'},
                             {'name': 'PARTNER INDUSTRIES GMBH', 'country': 'DE', 'kind': 'company', 'role': 'participant'},
                             {'name': 'NATIONAL LAB', 'country': 'FI', 'kind': 'research', 'role': 'participant'}]}
        co['network'] = [{'type': 'customer', 'name': 'Finnish Navy', 'status': 'verified',
                          'evidence': [{'quote': 'The Finnish Navy ordered …', 'url': 'https://news.example/a', 'date': None}]},
                         {'type': 'supplier', 'name': 'Partner Industries', 'status': 'candidate', 'evidence': []},
                         {'type': 'bogus', 'name': 'X'}]
        co['products'] = [{'name': 'Widget', 'role': 'makes', 'status': 'verified',
                           'evidence': [{'quote': 'makes the Widget', 'url': 'https://news.example/b'}]}]
        out = M.apply([co], self.root)
        prof = json.loads((self.root / 'atlas/company-profiles-v1.json').read_text())['profiles']
        pg = prof['testfirma-oy']['page']
        self.assertEqual(pg['v'], 2)
        self.assertEqual([f['value'] for f in pg['figures']], ['€2.5M', '1', '1', '1'])  # funding, projects, ongoing, coordinates
        types = {(n['type'], n['name']) for n in pg['network']}
        self.assertIn(('funder', 'European Commission · European Defence Fund'), types)
        self.assertIn(('group', 'Testfirma Sweden Ab'), types)  # same group, not a partner
        self.assertIn(('partner', 'PARTNER INDUSTRIES GMBH'), types)
        self.assertIn(('research', 'NATIONAL LAB'), types)
        self.assertIn(('customer', 'Finnish Navy'), types)
        self.assertNotIn('Partner Industries', {n['name'] for n in pg['network']})  # already there as an EDF partner
        self.assertNotIn('X', {n['name'] for n in pg['network']})
        urls = [x['url'] for x in pg['sources']]
        self.assertEqual(len(urls), len(set(urls)))  # one link, one number
        for n in pg['network'] + pg['products']:
            for i in n.get('src') or []:
                self.assertTrue(1 <= i <= len(urls))
        self.assertEqual(pg['products'][0]['name'], 'Widget')
        # the network and products are part of the card hash: a new relation rebuilds the card
        co2 = copy.deepcopy(co); co2['products'] = []
        self.assertNotEqual(M.card_hash(co['claims'], co['sources'], co['network'], co['products']),
                            M.card_hash(co2['claims'], co2['sources'], co2['network'], co2['products']))

    def test_card_from_us_contracts_only(self):  # EXP-035: a card made by the FIELD contracts step, no EDF
        co = {'company_id': 'co_us', 'name': 'Shield AI', 'country': 'US', 'reviewed': '2026-11-24', 'claims': [
            {'ref': 'b4:legal_name', 'value': 'SHIELD AI INC'},
            {'ref': 'b4:regno', 'value': {'scheme': 'US_UEI', 'value': 'DVEJNK717BB6'}},
            {'ref': 'b4:level', 'value': {'level': 'L3', 'confidence': 'verified', 'rule': 'R03'}},
            {'ref': 'b4:spend', 'value': {'kind': 'spend_total', 'register': 'USAspending.gov', 'buyer': 'US Department of Defense',
             'period': 'FY2025–26', 'amount': 14.7e6, 'currency': 'USD', 'count': 6, 'url': 'https://www.usaspending.gov/recipient/h/latest',
             'top_buyer': {'name': 'Department of the Navy', 'amount': 14.7e6}, 'buyers': [{'name': 'Department of the Navy', 'amount': 14.7e6}]}},
            {'ref': 'b4:ctr1', 'value': {'kind': 'contract', 'register': 'USAspending.gov', 'ref': 'N1', 'buyer': 'Department of the Navy',
             'title': 'V-BAT VTOL unmanned aircraft', 'amount': 11.3e6, 'currency': 'USD', 'date': '2025-09-03', 'end': '2099-12-01',
             'url': 'https://www.usaspending.gov/award/CONT_N1'}},
            {'ref': 'b4:sub1', 'value': {'kind': 'subcontract', 'register': 'USAspending.gov', 'supplier': 'ACME PARTS INC', 'country': 'US',
             'prime': 'SHIELD AI INC', 'date': '2025-09-30', 'url': 'https://www.usaspending.gov/search'}}],
              'sources': [{'ref': 'b4:reg', 'title': 'USAspending recipient profile (SAM UEI)', 'url': 'https://www.usaspending.gov/recipient/h/latest',
                           'kind': 'contract_register'}]}
        rows = json.loads((self.root / 'atlas/companies-directory-v1.json').read_text())
        rows['companies'].append({'name': 'Shield AI', 'country': 'US', 'city': None, 'status': 'from_news'})
        (self.root / 'atlas/companies-directory-v1.json').write_text(json.dumps(rows))
        out = M.apply([co], self.root)
        self.assertEqual(out['profiles_added'], ['US Shield AI'], out)
        card = json.loads((self.root / 'atlas/company-profiles-v1.json').read_text())['profiles']['shield-ai']
        self.assertIn('US$14.7M obligated to it by the Department of Defense in FY2025–26 across 6 contracts', card['about']['workspace'])
        pg = card['page']
        self.assertEqual(pg['figures'][0]['value'], 'US$14.7M')
        self.assertIn('almost all Department of the Navy', pg['figures'][0]['label'])
        self.assertEqual(pg['activity'][0]['title'], 'V-BAT VTOL unmanned aircraft')
        self.assertTrue(pg['activity'][0]['ongoing'])
        types = {(n['type'], n['name']) for n in pg['network']}
        self.assertIn(('customer', 'Department of the Navy'), types)
        self.assertIn(('supplier', 'ACME PARTS INC'), types)
        self.assertEqual(pg['facts'][-1][:2], ['UEI DVEJNK717BB6', 'Register'])

    def test_defence_scope_is_named(self):  # FIELD counts defence goods and R&D only since 25.11.2026
        co = copy.deepcopy(CO)
        co['claims'].append({'ref': 'b4:spend', 'value': {'kind': 'spend_total', 'register': 'USAspending.gov', 'buyer': 'US Department of Defense',
                             'period': 'FY2026–27', 'amount': 2.0e6, 'currency': 'USD', 'count': 3, 'url': 'https://www.usaspending.gov/recipient/h/latest',
                             'scope': 'DoD contracts for defence goods and defence R&D'}})
        M.apply([co], self.root)
        card = json.loads((self.root / 'atlas/company-profiles-v1.json').read_text())['profiles']['testfirma-oy']
        self.assertIn('by the Department of Defense for defence goods and defence R&D in FY2026–27', card['about']['workspace'])
        self.assertIn('US Department of Defense obligations for defence goods and R&D, FY2026–27', [f['label'] for f in card['page']['figures']])

    def test_withdrawn_card_leaves_the_site(self):  # owner 25.11.2026 «Yes, defence codes only»
        self.assertEqual(M.apply([copy.deepcopy(CO)], self.root)['profiles_added'], ['FI Testfirma Oy'])
        out = M.apply([], self.root, withdrawn=[{'name': 'Testfirma Oy', 'country': 'FI'}, {'name': 'Patria Oyj', 'country': 'FI'}])
        self.assertEqual(out['profiles_removed'], ['FI Testfirma Oy'])  # a manual profile (Patria) is never touched
        prof = json.loads((self.root / 'atlas/company-profiles-v1.json').read_text())['profiles']
        self.assertNotIn('testfirma-oy', prof)
        rows = json.loads((self.root / 'atlas/companies-directory-v1.json').read_text())['companies']
        self.assertEqual(next(r for r in rows if r['name'] == 'Testfirma Oy')['status'], 'unverified_candidate')
        self.assertEqual(M.apply([], self.root, withdrawn=[{'name': 'Testfirma Oy', 'country': 'FI'}])['profiles_removed'], [])


if __name__ == '__main__':
    unittest.main()
