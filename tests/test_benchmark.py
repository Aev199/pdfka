"""Run without Windows or the viewer: python tests/test_benchmark.py"""
import io
import struct
import unittest
from unittest.mock import Mock, patch

import benchmark as b


class BenchTest(unittest.TestCase):
    def test_start_race(self):
        proc = Mock()
        proc.poll.return_value = None
        server = object()
        with patch('builtins.open', side_effect=[FileNotFoundError(2,'not ready'),server]) as connect:
            self.assertIs(b.connect(proc,'check'),server)
            self.assertEqual(connect.call_count,2)
            self.assertEqual(connect.call_args.args[0],r'\\.\pipe\check')

    def test_response(self):
        data = b'zoomV=800.0 zoomR=10.667 res=5 vp=800x480 ready=1 q=0 why= '
        frame = struct.pack('<IHHiHI',17+len(data),1,1,0,3,len(data))+data+bytes(3)
        pipe = Mock()
        stream = io.BytesIO(frame)
        pipe.read.side_effect = lambda n: stream.read(min(n,3))
        self.assertEqual(b.state(b.request(pipe,b.IDLE)),(800,b.VP))
        pipe.write.assert_called_once_with(struct.pack('<IHHHiH',12,54,1,1,30000,0))

    def test_snap_query_encoding(self):
        data=b'primitives=123 nodes=15'
        frame=struct.pack('<IHHiHI',17+len(data),1,1,0,3,len(data))+data+bytes(3)
        pipe=Mock()
        stream=io.BytesIO(frame)
        pipe.read.side_effect=lambda n:stream.read(n)
        self.assertEqual(b.request(pipe,159,['snapquery',1,100,200]),data.decode())
        payload=struct.pack('<HHHI',159,1,3,9)+b'snapquery\0'+b''.join(struct.pack('<Hi',1,x) for x in (1,100,200))+b'\0\0'
        pipe.write.assert_called_once_with(struct.pack('<I',len(payload))+payload)

    def test_short_reply(self):
        with self.assertRaises(EOFError):
            b.exact(io.BytesIO(b'a'),3)


if __name__=='__main__':
    unittest.main()
