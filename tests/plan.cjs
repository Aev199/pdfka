let stream='1 1 1 rg 0 0 1400 760 re f 0 0 0 rg 0 0 0 RG 1 w 20 20 1360 720 re S\n';
function line(s){stream+=s+'\n'}
function label(x,y,s,z=10){line('BT /F '+z+' Tf '+x+' '+y+' Td ('+s+') Tj ET')}
line('q 35 95 1330 630 re W n .75 .79 .78 RG .45 w')
for(let i=50;i<1400;i+=100)line(i+' 95 m '+i+' 725 l S')
for(let i=100;i<730;i+=100)line('35 '+i+' m 1365 '+i+' l S')
line('.66 .45 .28 RG .65 w')
for(let y=-50;y<890;y+=19){
  line('0 '+y+' m 280 '+(y+125)+' 450 '+(y-155)+' 730 '+(y-25)+' c 1030 '+(y+140)+' 1120 '+(y-96)+' 1400 '+(y+38)+' c S')
}
line('q .978 .208 -.208 .978 90 -140 cm')
for(let [w,c] of [[91,'.27 .28 .29'],[88,'.95 .95 .94'],[68,'.37 .38 .38'],[66,'1 1 1']]){
  line(c+' RG '+w+' w -100 435 m 1550 435 l S 730 -100 m 730 1150 l S')
}
line('.2 .25 .25 RG .8 w [12 7] 0 d -100 435 m 1550 435 l S 730 -100 m 730 1150 l S [] 0 d')
for(let x of [70,280,490,840,1050,1260])for(let y of [110,280,525,690]){
  line('1 w .92 .92 .9 rg '+x+' '+y+' 148 80 re B 0 0 0 rg')
  label(x+54,y+36,'B-'+(1+Math.floor(x/10+y/5)),13)
  line('.45 w '+(x-10)+' '+(y-10)+' 168 100 re S')
  for(let t=0;t<5;t++) {
    let a=x+t*34,b=y-32
    line('.18 .43 .24 RG '+a+' '+b+' m '+(a+10)+' '+(b+10)+' l '+a+' '+(b+20)+' l '+(a-10)+' '+(b+10)+' l h S .2 .25 .25 RG')
  }
}
for(let [y,c] of [[374,'0 .35 .85'],[386,'.85 .15 .12'],[496,'0 .52 .48']]){
  line(c+' RG 1.7 w -80 '+y+' m 1560 '+y+' l S')
  for(let x=25;x<1450;x+=105){
    line('1 1 1 rg '+x+' '+(y-4)+' 8 8 re B 0 0 0 rg')
    label(x+12,y+3,(125+x/340+y/110).toFixed(2),9)
  }
}
line('Q Q')
label(42,54,'PDFka    /    SITE PLAN     1:500',20)
label(940,55,'SYNTHETIC DRAWING      |      A-01      |      01 / 01',14)
let pdf='%PDF-1.4\n',offset=[]
for(let obj of ['<< /Type /Catalog /Pages 2 0 R >>','<< /Type /Pages /Kids [3 0 R] /Count 1 >>','<< /Type /Page /Parent 2 0 R /MediaBox [0 0 1400 760] /Contents 4 0 R /Resources << /Font << /F 5 0 R >> >> >>','<< /Length '+stream.length+' >>\nstream\n'+stream+'endstream','<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']){
  offset.push(pdf.length); pdf+=offset.length+' 0 obj\n'+obj+'\nendobj\n'
}
const pos=pdf.length
pdf+='xref\n0 6\n0000000000 65535 f \n'+offset.map(x=>String(x).padStart(10,'0')+' 00000 n \n').join('')+'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n'+pos+'\n%%EOF\n'
require('fs').writeFileSync('Site-plan.pdf',pdf)

// A separate two-page PDF uses identical geometry but different printed scales.
const secondStream=stream.replace('SITE PLAN     1:500','SITE PLAN     1:100').replace('A-01      |      01 / 01','A-02      |      02 / 02')
const firstStream=stream.replace('01 / 01','01 / 02')
let multi='%PDF-1.4\n', offsets=[]
for (const obj of [
  '<< /Type /Catalog /Pages 2 0 R >>',
  '<< /Type /Pages /Kids [3 0 R 6 0 R] /Count 2 >>',
  '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 1400 760] /Contents 4 0 R /Resources << /Font << /F 5 0 R >> >> >>',
  '<< /Length '+firstStream.length+' >>\nstream\n'+firstStream+'endstream',
  '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
  '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 1400 760] /Contents 7 0 R /Resources << /Font << /F 5 0 R >> >> >>',
  '<< /Length '+secondStream.length+' >>\nstream\n'+secondStream+'endstream'
]) {
  offsets.push(multi.length); multi+=offsets.length+' 0 obj\n'+obj+'\nendobj\n'
}
const xref=multi.length
multi+='xref\n0 8\n0000000000 65535 f \n'+offsets.map(x=>String(x).padStart(10,'0')+' 00000 n \n').join('')+'trailer\n<< /Size 8 /Root 1 0 R >>\nstartxref\n'+xref+'\n%%EOF\n'
require('fs').writeFileSync('Multi-scale.pdf',multi)

// Isolated straight path with known geometry for the native snap test. The
// distinctive colour lets the test locate the actual rendered line at any DPI.
const snapStream='0.85 0 0.85 RG 3 w 100 160 m 500 160 l S\n0 0 0 rg BT /F 12 Tf 100 90 Td (400 pt - synthetic snap test) Tj ET\n'
let snapPdf='%PDF-1.4\n', snapOffsets=[]
for (const obj of [
  '<< /Type /Catalog /Pages 2 0 R >>',
  '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
  '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 320] /Contents 4 0 R /Resources << /Font << /F 5 0 R >> >> >>',
  '<< /Length '+snapStream.length+' >>\nstream\n'+snapStream+'endstream',
  '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>'
]) {
  snapOffsets.push(snapPdf.length); snapPdf+=snapOffsets.length+' 0 obj\n'+obj+'\nendobj\n'
}
const snapXref=snapPdf.length
snapPdf+='xref\n0 6\n0000000000 65535 f \n'+snapOffsets.map(x=>String(x).padStart(10,'0')+' 00000 n \n').join('')+'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n'+snapXref+'\n%%EOF\n'
require('fs').writeFileSync('Snap-plan.pdf',snapPdf)

// Analytic two-sheet engineering fixture. Geometry is deliberately different
// on each sheet to detect reuse of a stale page index. Keep the reference
// contour clear of the dense background so all four vertices are unambiguous.
function geometrySheet(rect, caption) {
  let s='0.72 0.78 0.81 RG 0.45 w\n';
  for(let y=25;y<=130;y+=7) {
    for(let x=20;x<860;x+=28) {
      s+=x+' '+y+' m '+(x+10)+' '+(y+5)+' '+(x+18)+' '+(y-5)+' '+(x+24)+' '+y+' c S\n';
    }
  }
  for(let y=465;y<=565;y+=12) {
    for(let x=20;x<860;x+=35) {
      s+=x+' '+y+' 25 8 re S\n';
    }
  }
  return s+'q 0.85 0 0.85 RG '+rect+' Q\n0 0 0 rg BT /F 14 Tf 35 175 Td ('+caption+') Tj ET\n';
}
const geometry1=geometrySheet('3 w 200 245 400 160 re S','A-01 | 400 x 160 pt | reference contour');
const geometry2=geometrySheet('2 0 0 2 210 210 cm 1.5 w 0 0 150 100 re S','A-02 | transformed 300 x 200 pt | rotated sheet');
let geometryPdf='%PDF-1.4\n', geometryOffsets=[];
for(const obj of [
  '<< /Type /Catalog /Pages 2 0 R >>',
  '<< /Type /Pages /Kids [3 0 R 6 0 R] /Count 2 >>',
  '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 900 600] /Contents 4 0 R /Resources << /Font << /F 5 0 R >> >> >>',
  '<< /Length '+geometry1.length+' >>\nstream\n'+geometry1+'endstream',
  '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
  '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 900 600] /Rotate 90 /Contents 7 0 R /Resources << /Font << /F 5 0 R >> >> >>',
  '<< /Length '+geometry2.length+' >>\nstream\n'+geometry2+'endstream'
]) {
  geometryOffsets.push(geometryPdf.length); geometryPdf+=geometryOffsets.length+' 0 obj\n'+obj+'\nendobj\n';
}
const geometryXref=geometryPdf.length;
geometryPdf+='xref\n0 8\n0000000000 65535 f \n'+geometryOffsets.map(x=>String(x).padStart(10,'0')+' 00000 n \n').join('')+'trailer\n<< /Size 8 /Root 1 0 R >>\nstartxref\n'+geometryXref+'\n%%EOF\n';
require('fs').writeFileSync('Geometry-plan.pdf',geometryPdf);
