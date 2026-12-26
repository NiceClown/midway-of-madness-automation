"""Beta 3 capture and cache tests. No desktop, keyboard, or mouse required."""
import threading
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

import fastcapture as fc
import ocr
import samples
import vision
from desktop import Screen
from launch_options import defaults, validated
from ocr import Stop


AREA=(-100,20,80,60)
HUD=(-65,55,20,20)


def image(rect,level):
    return np.full((rect[3],rect[2],3),level,np.uint8)


class StreamTests(TestCase):
    def make(self,read):
        self.now=1000
        self.source=Mock(read=read)
        stream=fc.FrameStream(AREA,factory=lambda _:self.source,
                              clock=lambda:self.now,frequency=1000)
        self.addCleanup(stream.close)
        return stream

    def test_old_presentations_and_timeout_cannot_duplicate_a_frame(self):
        packets=iter([None, (902,image(HUD,1)),(974,image(HUD,2)),
                      (974,image(HUD,3)),(990,image(HUD,4))])
        stream=self.make(lambda *args:next(packets))
        first=stream.grab(HUD,lambda:None)
        self.assertEqual(first[0,0,0],2)
        self.assertFalse(first.flags.writeable)
        self.assertEqual(stream.grab(HUD,lambda:None)[0,0,0],4)
        self.assertEqual(stream.last,990)
        stream.close()
        self.source.close.assert_called_once()

    def test_inflight_pre_click_frame_cannot_be_returned(self):
        entered=threading.Event()
        release=threading.Event()
        def read(rect,after):
            if not entered.is_set():
                entered.set()
                release.wait(1)
                return 1001,image(rect,1)
            return 1002,image(rect,2)
        stream=self.make(read)
        stream.prefetch(HUD)
        self.assertTrue(entered.wait(1))
        stream.invalidate()
        self.now=1002
        release.set()
        self.assertEqual(stream.grab(HUD,lambda:None)[0,0,0],2)

    def test_input_fence_applies_even_to_next_acquire(self):
        packets=iter((1000,1001))
        stream=self.make(lambda rect,after:(next(packets),image(rect,1)))
        stream.invalidate()
        self.now=1001
        stream.grab(HUD,lambda:None)
        self.assertEqual(stream.last,1001)

    def test_prefetched_frame_can_expire_or_change_origin(self):
        other=(-92,50,20,20)
        stream=self.make(lambda rect,after:(self.now,image(rect,-rect[0])))
        stream.prefetch(HUD)
        with stream.cv:
            self.assertTrue(stream.cv.wait_for(lambda:stream.packet is not None,1))
        self.now+=80
        stream.grab(HUD,lambda:None)
        self.assertEqual(stream.last,1080)
        self.now+=1
        stream.prefetch(HUD)
        with stream.cv:
            self.assertTrue(stream.cv.wait_for(lambda:stream.packet is not None,1))
        self.assertEqual(stream.grab(other,lambda:None)[0,0,0],92)
        with self.assertRaises(fc.CaptureUnavailable):
            stream.prefetch((-101,20,50,30))

    def test_invalid_sources_and_cancellation(self):
        for data in [(1001,image(HUD,50)),(999,image(HUD,0)),(999,image(AREA,1))]:
            stream=self.make(lambda *args:data)
            with self.assertRaises(fc.CaptureUnavailable):
                stream.grab(HUD,lambda:None)
            stream.close()
        stream=self.make(lambda *_:threading.Event().wait(.001) or None)
        with self.assertRaises(Stop):
            stream.grab(HUD,Mock(side_effect=[None,Stop("cancel")]))
        with self.assertRaisesRegex(fc.CaptureUnavailable,"Timed out"):
            stream.grab(HUD,lambda:None,.02)

    def test_duplication_releases_pointer_only_frames(self):
        source=fc.DXGICapture.__new__(fc.DXGICapture)
        source.area=AREA
        source.duplication=object()
        source._copy=Mock()
        def call(obj,slot,ret,sig,*args):
            if slot==8:
                info=args[1]._obj
                info.LastMouseUpdateTime=1130
                info.LastPresentTime=0
                info.AccumulatedFrames=0
            return 0
        with patch.object(fc,"_call",side_effect=call) as invoked:
            self.assertIsNone(source.read(HUD,1000))
            self.assertEqual([c.args[1] for c in invoked.call_args_list],[8,14])
        with patch.object(fc,"_call",return_value=fc.DXGI_ERROR_WAIT_TIMEOUT) as invoked:
            self.assertIsNone(source.read(HUD,1000))
            invoked.assert_called_once()
        source._copy.assert_not_called()


class CaptureTests(TestCase):
    def setUp(self):
        self.box=Screen.__new__(Screen)
        self.box.area=AREA
        self.box._stream=self.stream=Mock(last=0)
        self.box._async_mss=False
        self.box.capture_epoch=0
        self.box.check=Mock()
        self.ref=image(AREA,91)
        self.box._mss_frame=Mock(return_value=self.ref)

    def test_switch_reader_before_returning_wrong_colors(self):
        self.stream.grab.return_value=image(AREA,143)
        with patch.object(fc,"FrameStream") as factory,patch("builtins.print"):
            self.assertIs(self.box._stream_frame(AREA),self.ref)
            self.stream.close.assert_called_once()
            factory.assert_called_once_with(AREA,factory=fc.MSSCapture)
            self.assertEqual(self.box.capture_epoch,1)
            factory.return_value.grab.side_effect=RuntimeError("access lost")
            self.assertIsNone(self.box._stream_frame(AREA))
            self.assertIsNone(self.box._stream)
            self.assertEqual(self.box.capture_epoch,2)

    def test_small_animation_is_fine_but_clipped_reference_is_not(self):
        data=self.ref.copy()
        data[:4]=255
        self.assertTrue(fc.compatible_colors(data,self.ref))
        self.assertFalse(fc.compatible_colors(data,image(AREA,0)))
        self.assertFalse(fc.compatible_colors(data,image(HUD,91)))

    def test_gdi_does_not_preempt_the_settling_delay(self):
        self.box.prefetch_present()
        self.stream.prefetch.assert_called_once_with(AREA)
        self.box._async_mss=True
        self.box.prefetch_present()
        self.stream.prefetch.assert_called_once()

    def test_emergency_stop_is_not_a_backend_error(self):
        self.stream.grab.side_effect=Stop("lost focus")
        with self.assertRaises(Stop):
            self.box._stream_frame(AREA)
        self.assertEqual(self.box.capture_epoch,0)
        self.box._mss_frame.assert_not_called()

    def test_legacy_option_does_not_start_a_worker(self):
        with patch.dict("os.environ",MIDWAY_CAPTURE="mss"),patch.object(fc,"FrameStream") as ctor, \
                patch("builtins.print"):
            self.box._start_capture()
            self.assertIsNone(self.box._stream)
            ctor.assert_not_called()
        previous=defaults()
        previous.pop("gpu")
        self.assertTrue(validated(previous)["gpu"])
        self.assertFalse(validated(dict(previous,gpu=False))["gpu"])
        with self.assertRaises(ValueError):
            validated(dict(previous,gpu="false"))


class CacheTests(TestCase):
    def setUp(self):
        for cache in [vision._amount_cached,ocr._print_image_cached,samples._icon_pair]:
            cache.cache_clear()
            self.addCleanup(cache.cache_clear)
        self.a=image(AREA,140)[:20,5:25]

    def test_exact_price_cache_and_uncertainty(self):
        value=vision.Amount(np.ones((3,3),np.uint8),3,True,"900")
        with patch.object(vision,"_amount",side_effect=[Stop("unclear"),value,value,value]) as calc:
            with self.assertRaises(Stop):
                vision.amount(self.a,15,True)
            first=vision.amount(self.a,15,True)
            self.assertIs(vision.amount(self.a.copy(),15,True),first)
            with self.assertRaises(ValueError):
                first.tile[0,0]=0
            self.a[1,2,0]+=1
            vision.amount(self.a,15,True)
            vision.amount(self.a,15,False)
            self.assertEqual(calc.call_count,4)

    def test_sensitive_to_template_and_threshold_changes(self):
        template=self.a.copy()
        with patch.object(samples,"_icon_matches",side_effect=[True,False,False]) as match:
            self.assertTrue(samples.icon_matches(self.a,template))
            self.assertTrue(samples.icon_matches(self.a.copy(),template))
            template[2,3,1]=0
            self.assertFalse(samples.icon_matches(self.a,template))
            self.a[2,4,1]=1
            self.assertFalse(samples.icon_matches(self.a,template))
            self.assertEqual(match.call_count,3)
        tile=ocr.print_image(self.a)
        self.assertIs(ocr.print_image(self.a.copy()),tile)
        self.assertIsNot(ocr.print_image(self.a,low=117),tile)
        self.assertFalse(tile.flags.writeable)

    def test_native_columns_are_views_and_never_enter_small_tile_cache(self):
        screen=np.zeros((1000,800,3),np.uint8)
        tile=vision.column(screen,dict(columns=[(6,7,347,974)]),0)
        self.assertTrue(np.shares_memory(tile,screen))
        with patch.object(ocr,"_print_image",return_value=None):
            ocr.print_image(tile)
        self.assertEqual(ocr._print_image_cached.cache_info().currsize,0)
