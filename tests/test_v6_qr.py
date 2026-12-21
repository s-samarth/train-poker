"""Round-trip test of the offline QR generator with Android's ZXing decoder."""
import base64
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
import random
import shutil
from train_poker import qr_svg, join_url_from_host

ROOT = Path(__file__).parent
JAR = Path(os.environ['ZXING_JAR']) if os.environ.get('ZXING_JAR') else next(Path(os.environ.get('GRADLE_USER_HOME',Path.home()/'.gradle')).rglob('core-3.5.3.jar'), None)
JAVA = Path(os.environ['JAVA_HOME'])/'bin' if os.environ.get('JAVA_HOME') else Path(shutil.which('javac') or '/missing/javac').parent
JAVA_DECODER = '''
import java.nio.file.*;
import java.util.*;
import java.nio.charset.StandardCharsets;
import com.google.zxing.*;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.qrcode.QRCodeReader;
public class DecodeJoinQr {
    public static void main(String[] args) throws Exception {
        int count = 0;
        for(String line: Files.readAllLines(Paths.get(args[0]))) {
            String[] fields=line.split(" ");
            String expected=new String(Base64.getDecoder().decode(fields[0]),StandardCharsets.UTF_8);
            String matrix=fields[1];
            for(int scale: new int[]{3,7}) {
                int width=37*scale;
                int[] pixels=new int[width*width];
                Arrays.fill(pixels,0xFFFFFF);
                for(int y=0;y<29;y++) for(int x=0;x<29;x++) {
                    if(matrix.charAt(y*29+x)=='1') {
                        for(int yi=0;yi<scale;yi++) for(int xi=0;xi<scale;xi++) {
                            pixels[((y+4)*scale+yi)*width+(x+4)*scale+xi]=0;
                        }
                    }
                }
                Result result=new QRCodeReader().decode(new BinaryBitmap(new HybridBinarizer(new RGBLuminanceSource(width,width,pixels))));
                if(!expected.equals(result.getText())) throw new Exception(expected+" != "+result.getText());
                if(result.getBarcodeFormat()!=BarcodeFormat.QR_CODE) throw new Exception("Wrong barcode type.");
                count++;
            }
        }
        System.out.println("ZXing successfully decoded "+count+" QR rasterizations.");
    }
}
'''


class QRTests(unittest.TestCase):
    def test_host_validation(self):
        hosts = [
            ("10.222.207.101:8765","http://10.222.207.101:8765/?code=ABCD"),
            ("192.168.0.1","http://192.168.0.1/?code=ABCD"),
            ("172.31.255.254:65535","http://172.31.255.254:65535/?code=ABCD"),
            ("100.64.1.2:8765","http://100.64.1.2:8765/?code=ABCD"),
            ("169.254.33.6:8765","http://169.254.33.6:8765/?code=ABCD")
        ]
        for host, expected in hosts:
            self.assertEqual(join_url_from_host(host,'abcd'),expected)
        for host in [
            "localhost:8765","127.0.0.1:8765","0.0.0.0:8765","8.8.8.8:8765",
            "192.168.01.1:8765","192.168.256.1:8765","192.168.1.1:0",
            "192.168.1.1:65536","192.168.1.1:8765@evil.test",
            "192.168.1.1:8765/?code=ABCD","192.168.1.1:8765\nContent-Type: bad",
            "[::1]:8765","192.168.1.1:8765 ",""
        ]:
            with self.assertRaises(ValueError,msg=host):
                join_url_from_host(host,'ABCD')
        for code in ["", "A", "12345", "123 ", "!!!!", "AB<script>"]:
            with self.assertRaises(ValueError):
                join_url_from_host("192.168.0.1:8765",code)

    def test_roundtrip_with_zxing(self):
        if not JAR or not (JAVA/'javac').exists():
            self.skipTest('ZXing jar or Android JDK missing.')
        rng=random.Random(9982)
        urls=["http://10.222.207.101:8765/?code=FA9C",
              "http://192.168.255.254:65535/?code=FFFF",
              "http://192.168.0.1/?code=ABCD",
              "A"*53, "X"]
        for _ in range(100):
            host=f"10.{rng.randrange(256)}.{rng.randrange(256)}.{rng.randrange(1,255)}:{rng.randrange(1,65536)}"
            urls.append(join_url_from_host(host,f"{rng.randrange(65536):04X}"))
        with tempfile.TemporaryDirectory() as directory:
            directory=Path(directory)
            lines=[]
            for url in urls:
                svg=ET.fromstring(qr_svg(url))
                self.assertEqual(svg.attrib['viewBox'],"0 0 37 37")
                self.assertEqual(svg[0].attrib['fill'],"#fff")
                path=svg[1].attrib['d']
                bitmap=['0']*841
                # Render the SVG path coordinates rather than reusing qr_matrix.
                for x,y in re.findall(r'M(\d+) (\d+)h1v1h-1z',path):
                    self.assertTrue(4<=int(x)<=32 and 4<=int(y)<=32)
                    bitmap[(int(y)-4)*29+int(x)-4]='1'
                lines.append(base64.b64encode(url.encode()).decode()+" "+''.join(bitmap))
            (directory/'cases.txt').write_text('\n'.join(lines))
            (directory/'DecodeJoinQr.java').write_text(JAVA_DECODER)
            subprocess.run([str(JAVA/'javac'),'-cp',str(JAR),str(directory/'DecodeJoinQr.java')],check=True)
            subprocess.run([str(JAVA/'java'),'-cp',str(JAR)+os.pathsep+str(directory),'DecodeJoinQr',str(directory/'cases.txt')],check=True)
        with self.assertRaises(ValueError):
            qr_svg("A"*54)


if __name__=='__main__':
    unittest.main()
