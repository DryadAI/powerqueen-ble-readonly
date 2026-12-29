import struct,unittest
import powerqueen_read as p
def frame():
    a=bytearray(105);a[:7]=p.HEADER
    struct.pack_into('<II',a,8,13200,13200)
    struct.pack_into('<16H',a,16,3300,3300,3300,3300,*([0]*12))
    struct.pack_into('<ih',a,48,-2300,18)
    struct.pack_into('<HH',a,62,4700,10000)
    struct.pack_into('<H',a,90,47)
    a[-1]=sum(a[:-1])&255
    return a
class Test(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(p.decode(frame()),{'soc_percent':47,'voltage_v':13.2,'current_a':-2.3,'temperature_c':18})
    def test_corrupt(self):
        f=frame()
        for b in (f[:-1],f+b'x',bytes([1])+f[1:],f[:-1]+bytes([f[-1]^1])):
            with self.assertRaises(p.Hold):p.decode(b)
    def test_bad_semantics(self):
        f=frame();struct.pack_into('<H',f,90,101);f[-1]=sum(f[:-1])&255
        with self.assertRaises(p.Hold):p.decode(f)
    def test_fragments(self):
        for n in range(1,105):
            f=frame();a=p.Assembly();self.assertIsNone(a.add(f[:n]));self.assertEqual(a.add(f[n:]),p.decode(f))
    def test_status_constant(self):
        self.assertEqual(p.STATUS.hex(),'000004011355aa17')
if __name__=='__main__':unittest.main()
