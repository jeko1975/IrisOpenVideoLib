# Copyright (C) 2026 IrisOpenVideoLib contributors
# SPDX-License-Identifier: Apache-2.0
"""ONVIF WS-Discovery vendor hints and unicast fallback, offline: sockets are faked."""
import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from iris import discovery

CONFIG={'ip':'192.0.2.1','lan_network':'192.0.2.0/29'}
MESSAGE='urn:uuid:owner-test'


def reply(model,manufacturer,name=''):
    scopes=f'onvif://www.onvif.org/hardware/{model} onvif://www.onvif.org/manufacturer/{manufacturer}'
    if name:scopes=f'onvif://www.onvif.org/name/{name} '+scopes
    return (f'<s:Envelope xmlns:s="{discovery.SOAP}" xmlns:a="{discovery.ADDRESS}" xmlns:d="{discovery.DISCOVERY}">'
            f'<s:Header><a:RelatesTo>{MESSAGE}</a:RelatesTo></s:Header><s:Body><d:ProbeMatches><d:ProbeMatch>'
            '<d:Types>dn:NetworkVideoTransmitter</d:Types>'
            f'<d:Scopes>{scopes}</d:Scopes>'
            '<d:XAddrs>http://192.0.2.2:2020/onvif/device_service</d:XAddrs></d:ProbeMatch></d:ProbeMatches></s:Body></s:Envelope>').encode()


def parse(*args):
    return discovery.parse_reply(reply(*args),'192.0.2.2',CONFIG,{MESSAGE})[0]


class VendorHints(unittest.TestCase):
    def test_tapo_brand_only_in_name_scope_is_recognized(self):
        # Field reply of Tapo C310/C200: bare hardware, no manufacturer, brand in the name scope.
        for model in ('C310','C200'):
            with self.subTest(model=model):
                value=parse(model,'','Tapo%20'+model)
                self.assertEqual((value['provider'],value['model'],value['label']),('tapo',model,'Tapo '+model))
                self.assertEqual((value['onvif_port'],value['paths'],value['low_quality_path']),('2020','/stream1','/stream2'))

    def test_name_never_overrides_vendor_from_hardware_or_manufacturer(self):
        self.assertEqual(parse('EZVIZ_C6N','Hikvision','Tapo%20vecchia')['provider'],'hikvision')
        self.assertEqual(parse('C310','','Ingresso')['provider'],'generic')


class FakeSocket:
    created=[]
    def __init__(self,*args):self.closed=False;self.bound=None;self.created.append(self)
    def setsockopt(self,*args):pass
    def setblocking(self,value):pass
    def bind(self,value):self.bound=value
    def close(self):self.closed=True


class SilentOnMulticast:
    """Field case Tapo C100: no multicast reply, normal reply to a unicast probe."""
    def __init__(self):self.sent=[];self.connected=[];self.replied=set()
    async def sock_sendto(self,sock,data,target):self.sent.append((data.decode(),target,sock))
    async def sock_connect(self,sock,target):self.connected.append(target)
    async def sock_recvfrom(self,sock,length):
        await asyncio.sleep(0)
        sent=[data for data,target,owner in self.sent if owner is sock and target[0]=='192.0.2.4']
        if sock in self.replied or not sent:raise TimeoutError()
        self.replied.add(sock)
        message=sent[0].split('<a:MessageID>',1)[1].split('</a:MessageID>',1)[0]
        raw=reply('C100','','Tapo%20C100').replace(MESSAGE.encode(),message.encode()).replace(b'192.0.2.2',b'192.0.2.4')
        return raw,('192.0.2.4',3702)


class UnicastProbe(unittest.IsolatedAsyncioTestCase):
    async def test_camera_silent_on_multicast_is_identified_only_via_lan_unicast(self):
        fake=SilentOnMulticast();clock=[0]
        def now():clock[0]+=.025;return clock[0]
        FakeSocket.created=[]
        with patch.object(discovery.socket,'socket',FakeSocket),patch.object(discovery.asyncio,'get_running_loop',return_value=fake),patch.object(discovery,'time',SimpleNamespace(monotonic=now)):
            value=await discovery.discover(CONFIG,{},tcp_scan=True)
        row={row['host']:row for row in value['items']}['192.0.2.4']
        self.assertEqual((row['provider'],row['label'],row['paths']),('tapo','Tapo C100','/stream1'))
        unicast=[target for _,target,_ in fake.sent if not target[0].startswith('239.')]
        self.assertTrue(unicast and all(port==3702 and (host,2020) in fake.connected and host!='192.0.2.1' for host,port in unicast))
        self.assertTrue(all(sock.closed for sock in FakeSocket.created))


if __name__=='__main__':
    unittest.main()
