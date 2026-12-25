from unittest import TestCase

import numpy as np

from planner.geo import closest, decode_polyline, mile_markers


class GeoTests(TestCase):
    def test_decodes_the_example_from_googles_docs(self):
        points = decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@")
        expected = [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]
        np.testing.assert_allclose(points, expected)

    def test_one_marker_per_mile(self):
        north = np.array([(40.0, -100.0), (41.0, -100.0)])  # one degree is 69.1 miles
        markers = mile_markers(north, 69.1)
        self.assertEqual(len(markers), 70)
        self.assertAlmostEqual(markers[0][0], 40.0)
        self.assertAlmostEqual(markers[35][0], 40.5, delta=0.01)

    def test_closest_gives_the_row_and_the_miles(self):
        towns = np.array([(29.76, -95.37), (32.78, -96.80)])  # Houston, Dallas
        row, miles = closest(np.array([(32.73, -97.11)]), towns)  # Arlington
        self.assertEqual(row[0], 1)
        self.assertAlmostEqual(miles[0], 18, delta=1)
