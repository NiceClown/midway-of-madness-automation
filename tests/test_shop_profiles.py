"""No desktop access. Exercise stock geometry on synthetic control panels."""
import json
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from column_roll import Columns
from engine import read_config
from ocr import ROOT, Stop
from samples import Samples, check_layout, decode
from shop_profiles import bind_shop


class Profiles(TestCase):
    def setUp(self):
        self.cfg=read_config()
        self.samples=Samples(self.cfg["layout"],ROOT/"calibration/samples.json")
        self.controls=json.loads((ROOT/"calibration/controls.json").read_text(encoding="utf8"))
        self.frame=np.zeros((1440,2560,3),dtype=np.uint8)

    def paint(self,n,en=False):
        x,z=(347,2065) if n==3 else (146,2267)
        sign=decode(self.controls["shop"]) if en else self.samples.anchors["shop"]
        self.frame[258:578,x:x+71]=sign
        self.frame[109:161,z:z+53]=self.samples.anchors["close"]
        self.frame[1247:1382,1488:1495]=decode(self.controls["edge"])

    def test_four_columns_and_fixed_frame(self):
        self.paint(4)
        bind_shop(self.cfg,self.samples,self.frame,4,None)
        self.assertEqual([r[0] for r in self.cfg["layout"]["columns"]],[298,701,1104,1507])
        self.assertEqual(len(self.samples.data["layout"]["columns"]),3)
        shifted=self.frame.copy()
        shifted[1247:1382,1488:1495]=0
        with self.assertRaises(Stop):
            self.samples.guard(shifted)
        self.frame[:]=0
        self.paint(3)
        with self.assertRaises(Stop):
            self.samples.guard(self.frame)

    def test_no_virtual_fourth_column_or_second_shop(self):
        self.paint(3)
        with self.assertRaises(Stop):
            bind_shop(self.cfg,self.samples,self.frame,4,None)
        self.paint(4)
        with self.assertRaises(Stop):
            bind_shop(self.cfg,self.samples,self.frame,1,None)

    def test_wrong_language_pin_count_or_hud(self):
        self.paint(4,True)
        with self.assertRaises(Stop):
            bind_shop(self.cfg,self.samples,self.frame,2,None)
        self.cfg["client"]="en"
        with patch("english_shop._layout",return_value=self.cfg["layout"]["columns"]):
            with self.assertRaises(Stop):
                bind_shop(self.cfg,self.samples,self.frame,2,None)
        self.frame[1247:1382,1470:1477]=decode(self.controls["edge"])
        with patch("english_shop._layout",return_value=[[298+403*i,153,347,974] for i in range(4)]):
            with self.assertRaises(Stop):
                bind_shop(self.cfg,self.samples,self.frame,2,None)

    def test_overlap_of_last_two_columns(self):
        layout=self.cfg["layout"]
        layout["columns"].append(layout["columns"][-1])
        with self.assertRaises(Stop):
            check_layout(layout)

    def test_repeat_switch_uses_all_four_columns(self):
        self.paint(4)
        bind_shop(self.cfg,self.samples,self.frame,3,None)
        self.cfg.update(continuous=True,switch_after=1,blocked_columns=[1])
        columns=Columns(self.cfg,2)
        def advance():
            return columns.advance(dict(repeat=True,returned=2500,**{"from":"Mask","to":"Mask"}),2500)
        self.assertEqual([advance() for _ in range(4)],[3,0,2,3])
