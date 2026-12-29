import unittest
from unittest.mock import patch

import pyvisa

from oled_app.hardware.tonghui import TonghuiTH1992, TonghuiConnectionError, validate_connection


USB = "USB0::0x1234::0x5678::SN01::0::INSTR"


class UsbTests(unittest.TestCase):
    def setUp(self):
        factory = patch("pyvisa.ResourceManager")
        self.manager = factory.start().return_value
        self.addCleanup(factory.stop)
        self.manager.list_resources.return_value = (USB,)
        self.inst = self.manager.open_resource.return_value
        self.inst.write_raw.side_effect = len
        self.read = self.inst.visalib.read
        self.read.return_value = (b"Tonghui,TH1992,SN01", 0)

    def test_auto(self):
        with TonghuiTH1992("USBTMC") as device:
            self.manager.open_resource.assert_called_once_with(USB, open_timeout=3000)
            self.inst.write_raw.assert_called_once_with(b"*IDN?\n")
            self.read.return_value = (b"1,0.001,0,2e-6\r\n", 0)
            self.assertEqual(device.measure("1,2", 4), (1, .001, 0, 2e-6))
            self.assertTrue(3000 < self.inst.timeout <= 5000)
        self.inst.close.assert_called_once()
        self.manager.close.assert_called_once()

    def test_explicit_and_io_errors(self):
        for op in (self.read, self.inst.write_raw):
            with TonghuiTH1992(USB) as device:
                self.manager.list_resources.assert_not_called()
                op.side_effect = pyvisa.VisaIOError(-1073807339)
                with self.assertRaises(TonghuiConnectionError):
                    device.query("*IDN?")
                op.side_effect = None

    def test_no_guessing(self):
        for devices in ((), (USB, USB.replace("SN01", "SN02"))):
            self.manager.list_resources.return_value = devices
            with self.assertRaises((ValueError, OSError)):
                TonghuiTH1992("usbtmc")
        self.manager.open_resource.assert_not_called()
        self.read.return_value = (b"Other,Model", 0)
        with self.assertRaises(RuntimeError):
            TonghuiTH1992(USB)
        self.inst.close.assert_called_once()
        with self.assertRaises(ValueError):
            validate_connection("USB0::123::456::SN::RAW")
