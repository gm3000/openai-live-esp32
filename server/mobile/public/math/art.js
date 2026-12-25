const svgDefs=document.querySelector('defs')
// Source coordinates in the supplied 1408 × 1536 illustration. Each view draws
// the same sheet. The leaf or flower pivots where its stem meets the head.
const sprites={
 blue:{
   box:'1129 622 163 311', pivot:[1235,831],
   head:'1115 757 174 174', sprout:.30,
   body:'M1215 822L1225 820L1251 837C1265 857 1260 891 1231 913Q1234 935 1218 920Q1199 923 1183 918Q1174 928 1169 918L1171 915C1149 902 1141 878 1149 855Q1160 821 1215 822Z',
   crown:'M1216 824C1250 813 1277 778 1264 741L1253 719C1237 766 1189 756 1188 721C1164 752 1112 731 1146 698Q1152 692 1168 692C1110 681 1167 633 1192 662C1199 615 1266 619 1242 669C1291 639 1309 704 1260 709L1247 707L1267 739C1286 778 1275 811 1249 839Z'
 },
 snowball:{
   box:'318 49 298 441', pivot:[372,284],
   body:'M356 287L380 274C440 274 473 323 432 377Q438 396 466 384C503 321 608 348 608 419C607 490 493 514 461 441L457 411L441 410Q448 431 437 452L445 464Q448 478 429 465L424 460L402 458L392 468Q378 475 385 462L395 452C377 427 422 388 393 376C354 364 339 326 356 287Z',
   crown:'M359 291C329 233 327 199 359 158Q360 138 379 125C325 134 306 98 343 81Q362 74 386 100C342 41 430 45 425 94C452 66 513 124 450 126C512 151 466 206 425 146C426 182 373 188 361 164C339 204 354 248 386 277Z'
 },
 stone:{
   box:'49 149 240 328', pivot:[199,285],
   head:'50 203 274 274', sprout:.54,
   body:'M89 391L117 319Q150 282 179 285L205 283Q231 286 247 301L257 305L279 382Q282 391 270 407L274 423Q286 433 274 434L265 419C258 429 243 444 218 454Q229 473 213 469L207 460Q175 471 145 454Q136 470 130 462L135 451Q103 429 89 391Z',
   crown:'M186 288Q205 221 178 178L168 177Q153 202 125 211Q82 217 57 243C60 163 110 142 158 165Q183 163 182 178C199 192 212 245 213 285Z'
 },
 red:{
   box:'841 115 218 327', pivot:[875,266],
   head:'821 204 156 156', sprout:.36,
   chin:'M839 253H947V331Q918 354 895 355Q864 356 839 322Z',
   body:'M862 266L888 260C953 261 958 338 906 355Q919 360 935 344Q948 335 948 348L934 357Q919 370 917 370C920 389 925 407 910 419Q923 438 911 436L900 423L887 423L877 434Q862 438 874 419C850 392 899 364 877 351C843 333 838 295 862 266Z',
   crown:'M863 269C856 230 877 184 912 163Q937 124 966 122C1010 116 1029 152 1050 160C1013 158 992 188 949 169Q925 160 914 162C882 192 876 222 888 264Z'
 },
 wave:{
   box:'473 563 174 217', pivot:[575,621],
   body:'M568 621L587 613Q630 612 641 640Q647 672 621 693L631 687Q642 677 640 691L619 710Q619 750 608 761Q622 780 601 768L593 761L588 771Q581 776 579 763Q553 777 570 760Q577 757 579 749C570 730 599 704 585 695C559 683 544 648 568 621Z',
   crown:'M568 627Q563 594 550 581C520 642 505 600 480 620Q492 554 550 580Q574 589 592 616Z'
 },
 violet:{
   box:'905 1065 467 397', pivot:[1139,1222],
   head:'1023 1140 228 228', sprout:.42,
   chin:'M1033 1190H1240L1226 1272Q1202 1281 1208 1320L1196 1350Q1154 1373 1117 1356L1052 1326Z',
   body:'M1119 1220L1156 1217L1179 1222Q1190 1193 1201 1194Q1208 1196 1197 1202Q1187 1208 1184 1224L1205 1235Q1222 1211 1230 1219Q1234 1222 1225 1223Q1216 1223 1208 1238Q1223 1250 1226 1283L1236 1278L1246 1281Q1246 1252 1276 1264Q1291 1243 1304 1259Q1318 1247 1324 1270Q1330 1263 1342 1272Q1359 1262 1352 1287Q1372 1294 1353 1323Q1376 1342 1341 1353Q1352 1370 1326 1378Q1321 1394 1295 1394Q1292 1406 1271 1396Q1249 1399 1230 1382L1209 1389Q1212 1416 1189 1435L1194 1449Q1198 1461 1188 1454L1172 1438L1146 1437Q1123 1461 1123 1448L1130 1435C1107 1412 1112 1385 1126 1357Q1052 1337 1077 1263Q1065 1248 1046 1254Q1036 1251 1047 1248Q1065 1246 1079 1258L1097 1237Q1080 1214 1064 1212Q1054 1203 1070 1207Q1090 1216 1100 1233Z M1193 1351L1206 1340L1219 1371L1203 1368Z',
   crown:'M1123 1225C1124 1184 1107 1141 1068 1110Q1055 1100 1042 1110Q1008 1135 974 1127Q937 1124 916 1140Q954 1036 1071 1107Q1141 1147 1155 1223Z'
 },
 yellow:{
   box:'1099 129 297 315', pivot:[1189,269],
   head:'1094 202 165 165', sprout:.32,
   chin:'M1097 252H1253V337L1210 355Q1179 366 1144 350L1097 322Z',
   body:'M1173 262L1205 267Q1221 276 1225 297L1245 296Q1233 331 1207 337L1190 357Q1191 368 1201 390Q1207 407 1196 421Q1210 440 1195 436L1186 425L1176 425L1166 436Q1150 439 1165 421C1138 397 1167 366 1158 357Q1141 349 1131 330Q1110 323 1105 291L1128 297Q1140 270 1173 262Z',
   crown:'M1171 266Q1202 212 1252 184C1269 180 1272 148 1307 140C1336 129 1361 147 1386 164C1358 167 1340 197 1296 189Q1263 181 1254 185Q1219 217 1204 272Z'
 }
}

// Front badge, left arrival and right arrival. A single drawing can face both ways.
const teams=[
 ['blue','snowball','blue'],
 ['stone','stone','stone'],
 ['red','red','wave'],
 ['violet','violet','violet'],
 ['yellow','yellow','yellow']
]
for(const [key,s] of Object.entries(sprites)){
 const parts=['body','crown']
 if(s.chin)parts.push('chin')
 svgDefs.insertAdjacentHTML('beforeend',parts.map(part=>
   `<clipPath id="${key}-${part}"><path clip-rule="evenodd" d="${s[part]}"/></clipPath>`
 ).join(''))
}

function art(t,left=null){
 const icon=left===null
 const key=teams[t][icon?0:left?1:2], s=sprites[key]
 const [x,y]=s.pivot, zoom=icon?s.sprout:1
 const flip=!icon && (left?key==='yellow':['stone','wave','violet'].includes(key))
 const layer=part=>`<g clip-path="url(#${key}-${part})"><use href="#sheet"/></g>`
 const face=icon&&s.chin?`<g clip-path="url(#${key}-chin)">${layer('body')}</g>`:layer('body')
 return `<svg viewBox="${icon?s.head:s.box}" preserveAspectRatio="xMidYMid meet" aria-hidden="true" ${flip?'style="transform:scaleX(-1)"':''}>
    ${face}
    <g transform="translate(${x} ${y}) scale(${zoom}) translate(${-x} ${-y})">
      <g class="crown" style="transform-origin:${x}px ${y}px">${layer('crown')}</g>
    </g>
  </svg>`
}

function treasure(t){
 const symbols=[
  '<path fill="#56ceff" d="M3 18 13 6h22l10 12-21 25Z"/><path fill="#c0f7ff" d="M3 18 13 6h8l-6 12 9 25Z"/><path fill="#2587ea" d="m24 43 9-25h12Z"/><path fill="#edffff" d="m15 18 9-12 9 12Z"/>',
  '<path fill="#fff2bd" d="M32 3A21 21 0 1 0 45 32 18 18 0 0 1 32 3Z"/><path fill="#ffc564" d="M5 17q0 25 36 20A21 21 0 0 1 5 17M36 7l3 8 7 3-7 3-3 8-3-8-7-3 7-3Z"/>',
  '<path fill="#9ceb85" d="M23 14Q24 0 40 3Q36 14 23 14Z"/><path stroke="#ad672e" stroke-width="4" stroke-linecap="round" d="M23 17q0-8-5-12"/><path fill="#ffbf35" d="M24 14C-5 2 3 44 16 44Q24 42 32 44C45 44 53 2 24 14Z"/><path fill="#ff8d30" d="M8 33Q30 47 43 21Q40 45 31 44L24 43Q12 47 8 33"/><ellipse fill="#fff4ae" cx="15" cy="21" rx="4" ry="5"/>',
  '<path fill="#c293ff" d="m23 2 16 13 2 19-18 11L6 34l4-19Z"/><path fill="#8a58ee" d="m23 45 6-25 10-5 2 19Z"/><path fill="#f2d9ff" d="M10 15 23 2l6 18Z"/><path fill="#ad6df6" d="m10 15 13 30L6 34Z"/>',
  '<path fill="#ffd554" stroke="#ffb32e" stroke-width="3" stroke-linejoin="round" d="m24 4 6 13 15 2-11 10 3 15-13-7-13 7 3-15L3 19l15-2Z"/><path fill="#fff7c0" d="m24 4 1 21-22-6 15-2Z"/><path fill="#ff983c" d="m25 25 9 4 3 15-13-7Z"/>'
 ]
 return '<svg viewBox="0 0 48 48" aria-hidden="true">'+symbols[t]+'</svg>'
}
function equation(q,solved){
 const strokes={
  '+':'M10 40H60M35 15V65','−':'M10 40H60','=':'M10 26H60M10 54H60',
  '?':'M11 20C12 -4 60 -3 59 20C58 37 35 33 35 50M35 73V73.2'
 }
 return q.expression.map(n=>{
   if(typeof n==='number')return '<span>'+n+'</span>'
   const mark='<svg viewBox="0 -5 70 90" aria-hidden="true"><path d="'+strokes[n]+'"/></svg>'
   return n==='?'?'<span class="blank">'+(solved?q.answer:mark)+'</span>':mark
 }).join('')
}
