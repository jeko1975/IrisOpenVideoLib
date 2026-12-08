# Copyright (C) 2026 IrisOpenVideoLib contributors
# SPDX-License-Identifier: Apache-2.0
"""ONVIF PTZ presets: fake camera replies, no network."""
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET
from iris.core.errors import RecordingError
from iris.onvif.device import Onvif

ROW={'host':'192.0.2.55','username':'fixture','password':'fixture-only','provider':'tapo','onvif_port':'2020'}


class Presets(unittest.TestCase):
    def device(self):
        device=Onvif(ROW);device.paths['ptz']='/onvif/ptz_service';device.profiles=[{'lens':1,'token':'p1','configuration':'ptz'}];return device

    def test_full_preset_list_refuses_set_without_sending_it(self):
        # Tapo C200 (field, December 2026): SetPreset "succeeds" and saves nothing when 8 of 8 are used.
        device=self.device()
        replies={'GetConfigurationOptions':'<E><ContinuousPanTiltVelocitySpace><URI>urn:pan</URI></ContinuousPanTiltVelocitySpace></E>',
                 'GetNodes':'<E><PTZNode HomeSupported="false"><MaximumNumberOfPresets>2</MaximumNumberOfPresets></PTZNode></E>',
                 'GetPresets':'<E><Preset token="1"><Name>A</Name></Preset><Preset token="2"><Name>B</Name></Preset></E>'}
        calls=[]
        def call(service,method,content=''):
            calls.append(method);return ET.fromstring(replies.get(method,'<E/>'))
        with patch.object(device,'call',side_effect=call):
            cap=device.capabilities(1);self.assertEqual((cap['max_presets'],len(cap['presets']),cap['preset_supported']),(2,2,True))
            with self.assertRaises(RecordingError):device.preset(1,'set',name='nuova')
            self.assertNotIn('SetPreset',calls)
            replies['GetPresets']='<E><Preset token="1"><Name>A</Name></Preset></E>';device.cached.clear()
            device.preset(1,'set',name='nuova');self.assertIn('SetPreset',calls)
            self.assertNotIn('1',device.cached)  # The list is read again after a change.


if __name__=='__main__':
    unittest.main()
