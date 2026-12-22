#!/usr/bin/env python3

import unittest

from bs4 import BeautifulSoup

from losalamoslegals import fetch_ordinances, fetch_RFPs
from datetime import datetime


class TestLosAlamosMtgs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pass

    @classmethod
    def tearDownClass(cls):
        pass

    def test_meetinglist(self):
        ords = fetch_ordinances('test/files/losalamos-ordinances.html')
        # for ord in ords:
        #     print(ord['date'], ord['title'], ord['link'])
        self.assertEqual(len(ords), 44)
        self.assertEqual(ords[0]['title'],
                         'NOTICE OF ADOPTION OF CODE ORDINANCE 02-352')
        self.assertEqual(ords[0]['date'], '2026-12-17')
        self.assertEqual(ords[-1]['title'],
                         'NOTICE OF CODE ORDINANCE NO. 02-379')

        rfps = fetch_RFPs(srcfile='test/files/losalamos-RFPs.json')
        # for rfp in rfps:
        #     print(rfp['DateClose'], rfp['ProjectName'],
        #           rfp['Department'], rfp['link'])

        self.assertEqual(len(rfps), 7)
        self.assertEqual(rfps[0]['DateClose'], '2027-01-28 21:00:00')
        self.assertEqual(rfps[0]['ProjectName'],
                         'On-Call Open Space Restoration')
        self.assertEqual(rfps[0]['Department'],
                         'COMMUNITY SERVICES - Parks and Open Space')
        self.assertEqual(rfps[0]['link'],
                     'https://losalamosnm.bonfirehub.com/opportunities/239763')


if __name__ == '__main__':
    unittest.main()


