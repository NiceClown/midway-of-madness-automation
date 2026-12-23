"""English inspection never controls a desktop or needs a running game."""
import contextlib
import io
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import Mock, patch

import numpy as np

import i18n
from augment_scan import english_readings, resolve
from augments import Approval, catalogue
from english_shop import inspect, menu_labels
from launch_options import command, defaults, preferences, save
from launcher import Launcher
from ocr import Stop
from shop import args_for, main


class EnglishClient(unittest.TestCase):
    def test_file_is_never_live_and_live_needs_explicit_confirmation(self):
        base=["--client","en","--item","Vanguard","--hero","Marci","--column","4"]
        self.assertFalse(args_for(["scan",*base]).inspection)
        self.assertTrue(args_for(["scan",*base,"--file","shop.png"]).inspection)
        self.assertFalse(args_for(["scan",*base,"--file","shop.png","--native-frame"]).inspection)
        with contextlib.redirect_stderr(io.StringIO()):
            for command_line in (["live",*base],["live",*base,"--confirm","SOLO","--file","x.png"],
                                 ["roll",*base,"--confirm","SOLO","--file","x.png"],
                                 ["live",*base,"--collect","--find-only","--confirm","SOLO"]):
                with self.assertRaises(SystemExit):
                    args_for(command_line)


    def test_english_diagnostics_need_no_russian_profile(self):
        with patch("shop.Samples") as profile,patch("shop.WindowsOCR") as worker,contextlib.redirect_stdout(io.StringIO()):
            main(["doctor","--client","en"])
            worker.assert_called_once_with(client="en")
            worker.return_value.close.assert_called_once()
            profile.assert_not_called()

    def test_preference_and_command(self):
        values=dict(defaults(),client="en",collect=True)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"launcher.json"
            save(values,path)
            self.assertEqual(preferences(path),values)
        opts=args_for(command(values)[6:])
        self.assertEqual((opts.client,opts.mode,opts.collect),("en","scan",True))
        live=args_for(command(values,live=True)[6:])
        self.assertEqual((live.client,live.mode,live.collect,live.confirm),("en","live",True,"SOLO"))
        with self.assertRaises(ValueError):
            command(dict(values,client="other"))
        values.pop("client")
        self.assertEqual(args_for(command(values)[6:]).client,"ru")

    def test_live_flags_fail_before_capture(self):
        with patch("desktop.Screen") as screen,patch("shop.Live") as driver,contextlib.redirect_stderr(io.StringIO()):
            for mode in ("live","roll"):
                with self.assertRaises(SystemExit):
                    main([mode,"--client","en","--confirm","SOLO"])
            screen.assert_not_called()
            driver.assert_not_called()

    def test_file_input_only_loads_english(self):
        with patch("desktop.Screen") as screen,patch("desktop.Mouse") as mouse,patch("shop.WindowsOCR") as worker, \
                patch("shop.load_image"),patch("english_shop.inspect",return_value=[]),contextlib.redirect_stdout(io.StringIO()):
            main(["scan","--client","en","--item","Crystalys","--hero","Gyrocopter","--file","shop.png"])
            self.assertEqual(worker.call_args.kwargs["client"],"en")
            worker.return_value.close.assert_called_once()
            screen.assert_not_called()
            mouse.assert_not_called()

    def test_all_picker_captions_round_trip(self):
        with patch.object(i18n,"language","en"):
            for hero,group in catalogue().items():
                for effect in group.values():
                    result=resolve(hero,i18n.effect_name(effect),i18n.effect_title(effect),english=True)
                    self.assertEqual(result,effect.id)

    def test_ingame_labels_bind_to_ability(self):
        self.assertEqual(resolve("Marci","Dispose","IMPACT DAMAGE: +100",english=True),"dispose-a0847f33")
        self.assertEqual(resolve("Marci","Unleash","DURATION: +2 STRIKES PER FURY: +1",english=True),"unleash-13b4e552")
        self.assertEqual(resolve("Gyrocopter","Call Down","RADIUS: +75 MISSILE SLOW: +20%",english=True),"calldown-41519894")
        with self.assertRaises(Stop):
            resolve("Gyrocopter","Call Down","RADIUS: +75 STRIKES: +2",english=True)

    def test_disagreement_never_confirms(self):
        worker=Mock()
        worker.batch.side_effect=[{(1,0):"Call Down",(1,1):v} for v in ("Missile Damage Strikes","Radius Missile Slow")]
        with self.assertRaises(Stop):
            english_readings({1:np.zeros((201,347,3),np.uint8)},"Gyrocopter",worker)
        self.assertEqual([c.args[0] for c in worker.batch.call_args_list],["en-US","en-US"])

    def test_whole_menu_rows(self):
        worker=Mock()
        panel=np.zeros((114,190,3),np.uint8)
        for second,third,expected in (("Lock Combining","Mark for Sell",None),
                                      ("Unlock Combining","Sell","Sell"),("Lock Combining","Sell now",None)):
            worker.batch.return_value={(i,j):word for i,word in enumerate(("Show in Shop",second,third)) for j in range(2)}
            self.assertEqual(menu_labels(panel,worker),("Show in Shop",second,expected))
        worker.batch.return_value[1,1]="Unlock Combining"
        self.assertIsNone(menu_labels(panel,worker)[1])

    def test_filters_stay_on_correct_column(self):
        frame=np.zeros((974,347*3,3),np.uint8)
        rows=[(i*347,0,347,974) for i in range(3)]
        names=["Crystalys","Desolator","Crystalys"]
        pool=Approval("Gyrocopter",("calldown-41519894",))
        with patch("english_shop._layout",return_value=rows),patch("english_shop._titles",return_value=names), \
                patch("english_shop.penalty_rows",side_effect=[(2,),(),()]), \
                patch("english_shop.read_offer",return_value=((1,"calldown-41519894"),)) as read:
            found=inspect(frame,Mock(),pool.hero,"Crystalys",approval=pool)
            self.assertEqual([x.matches for x in found],[False,False,True])
            read.assert_called_once()

    def test_english_ui_and_file_dialog(self):
        root=tk.Tk()
        root.withdraw()
        with patch("launcher.preferences",return_value=defaults()),patch("launcher.read_pools",return_value={}), \
                patch("launcher.subprocess.Popen") as start,patch("launcher.filedialog.askopenfilename",return_value=""):
            ui=Launcher(root)
            try:
                ui.client_var.set(ui.clients["en"])
                ui.switch_client()
                self.assertEqual(ui.values()["client"],"en")
                self.assertEqual(str(ui.live["state"]),"normal")
                self.assertEqual(str(ui.image_button["state"]),"normal")
                ui.column.set(ui.columns[3])
                self.assertEqual(ui.values()["column"],4)
                ui.start(True,"never.png")
                ui.open_image()
                ui.busy(True)
                self.assertEqual(str(ui.live["state"]),"disabled")
                ui.busy(False)
                self.assertEqual(str(ui.live["state"]),"normal")
                ui.client_var.set(ui.clients["ru"])
                ui.switch_client()
                self.assertEqual(str(ui.live["state"]),"normal")
                start.assert_not_called()
            finally:
                root.after_cancel(ui.poll_id)
                root.destroy()
