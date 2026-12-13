"""Create a small multi-resolution Windows ICO from our original SVG."""
import os
import struct
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QByteArray,QBuffer,QIODevice,Qt
from PySide6.QtGui import QGuiApplication,QImage,QPainter
from PySide6.QtSvg import QSvgRenderer

root=Path(__file__).resolve().parents[1]
app=QGuiApplication.instance() or QGuiApplication([])
renderer=QSvgRenderer(str(root/'funtime_finance/assets/logo.svg'))
blobs=[]
for size in (16,32,48,256):
    img=QImage(size,size,QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p=QPainter(img)
    renderer.render(p)
    p.end()
    data=QByteArray()
    buffer=QBuffer(data)
    buffer.open(QIODevice.WriteOnly)
    img.save(buffer,'PNG')
    blobs.append((size,bytes(data)))
offset=6+16*len(blobs)
out=bytearray(struct.pack('<HHH',0,1,len(blobs)))
for size,data in blobs:
    out+=struct.pack('<BBBBHHII',size%256,size%256,0,0,1,32,len(data),offset)
    offset+=len(data)
out+=b''.join(data for _,data in blobs)
(root/'funtime_finance/assets/logo.ico').write_bytes(out)
print('Created logo.ico')
