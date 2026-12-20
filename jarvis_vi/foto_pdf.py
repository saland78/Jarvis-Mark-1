"""Trasporto di JPEG grandi in una pagina PDF, senza ricampionare la foto."""
import io
from PIL import Image

def pagina(raw):
    with Image.open(io.BytesIO(raw)) as im:
        if im.format not in ('JPEG','MPO') or im.mode not in ('RGB','L'):
            raise ValueError('JPEG non compatibile')
        w,h=im.size
        o=im.getexif().get(274,1)
        colore='DeviceRGB' if im.mode=='RGB' else 'DeviceGray'
    scala=1000/max(w,h)
    x,y=round(w*scala,4),round(h*scala,4)
    a,b=(y,x) if o in (5,6,7,8) else (x,y)
    m={2:(-x,0,0,y,x,0),3:(-x,0,0,-y,x,y),4:(x,0,0,-y,0,y),
       5:(0,-x,-y,0,y,x),6:(0,-x,y,0,0,x),7:(0,x,y,0,0,0),
       8:(0,x,-y,0,y,0)}.get(o,(x,0,0,y,0,0))
    draw=('q '+' '.join(map(str,m))+' cm /Foto Do Q').encode()
    def stream(data,attrs=''):
        return f'<< {attrs} /Length {len(data)} >>\nstream\n'.encode()+data+b'\nendstream'
    objs=[b'<< /Type /Catalog /Pages 2 0 R >>',
          b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
          f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {a} {b}] /Resources << /XObject << /Foto 4 0 R >> >> /Contents 5 0 R >>'.encode(),
          stream(raw,f'/Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace /{colore} /BitsPerComponent 8 /Filter /DCTDecode'),
          stream(draw)]
    pdf=bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')
    offsets=[]
    for i,obj in enumerate(objs,1):
        offsets.append(len(pdf))
        pdf.extend(f'{i} 0 obj\n'.encode()+obj+b'\nendobj\n')
    start=len(pdf)
    pdf.extend(b'xref\n0 6\n0000000000 65535 f \n')
    for pos in offsets:
        pdf.extend(f'{pos:010} 00000 n \n'.encode())
    pdf.extend(f'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n'.encode())
    return bytes(pdf)
