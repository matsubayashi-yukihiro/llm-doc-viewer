// Print the six-page sample with selectable text, internal links and vector figures.
import { readFileSync } from "node:fs"
import { launchChromium } from "./chromium.mjs"

const { name } = JSON.parse(readFileSync(new URL("../package.json", import.meta.url), "utf8"))
const manual = `<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<title>AURA H1 取扱説明書.pdf — ${name}</title>
<style>
@page{size:760px 1096px;margin:0}
:root{font-synthesis:weight}
*{box-sizing:border-box}
body,h1,h2,h3,p,ol{margin:0}
svg{display:block}
.ico{flex:none;width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.sprite{position:absolute;overflow:hidden;width:0;height:0}
.paper{
  position:relative;break-after:page;print-color-adjust:exact;width:760px;height:1096px;
  padding:38px 60px 0;background:#fff;color:#22252a;white-space:normal;
  text-align:left;font:400 16px/1.85 Arial,"Hiragino Sans","Noto Sans JP","Yu Gothic","Meiryo",sans-serif;letter-spacing:.01em;
}
.paper-head,.page-footer{display:flex;align-items:center;justify-content:space-between;color:#686d73;font-size:12px;letter-spacing:.04em;border-bottom:1px solid #cdd0d3;padding-bottom:13px}
.aura{font-family:Arial,sans-serif;font-size:16px;line-height:1.2;font-weight:800;color:#22252b;letter-spacing:.16em}
.aura em{font-style:normal;font-weight:400;letter-spacing:.02em;margin-left:8px}
.page-footer{position:absolute;bottom:29px;left:60px;right:60px;border:0;border-top:1px solid #d4d6d9;padding:13px 0 0;font-family:Arial,sans-serif}
.page-footer b{color:#3d4046;font-size:15px}
.lead{position:relative;display:flex;flex-direction:column;align-items:flex-start;justify-content:center;min-height:258px;padding:32px 0 27px}
.section-num{font:bold 14px/1 Arial,sans-serif;color:#db5128;letter-spacing:.1em;display:flex;align-items:center;gap:11px;margin-bottom:17px}
.section-num::after{content:"";width:37px;height:2px;background:#ec623b}
.paper h1{font-size:33px;letter-spacing:.025em;line-height:1.38;margin-bottom:19px}
.paper p{color:#35383d}
.lead p{max-width:356px}
.lead.compact{min-height:0;padding:43px 0 12px}
.lead.compact p{max-width:none}
.product{width:272px;height:245px;position:absolute;right:-4px;top:50%;transform:translateY(-49%)}
.paper h2{display:flex;align-items:center;font-size:21px;line-height:1.5;margin:33px 0 17px;letter-spacing:.03em}
.paper h2::before{display:block;content:"";height:21px;width:4px;border-radius:1px;background:#ed6239;margin-right:12px}
.lead:not(.compact) + h2{margin-top:14px}
.paper h3{font-size:17px;margin:20px 0 4px}
.paper table{border-collapse:collapse;width:100%;font-size:15px;line-height:1.5;text-align:left;border-top:1px solid #babfc4;border-bottom:1px solid #cbd0d5;font-variant-numeric:tabular-nums}
.paper tr+tr,.paper tbody tr:first-child{border-top:1px solid #dce0e3}
.paper th{font-size:14px;padding:12px 13px;background:#f1f2f4;font-weight:600;color:#41454b}
.paper td{padding:15px 13px}
.paper td:first-child{font-weight:600;white-space:nowrap}
.paper td .ico{display:inline-block;vertical-align:-4px;width:20px;height:20px;margin-right:9px}
.paper .modes th:nth-child(2),.paper .modes td:nth-child(2),.paper .modes th:nth-child(3),.paper .modes td:nth-child(3){text-align:center}
.paper .note{color:#696e75;font-size:13px;margin-top:11px;line-height:1.7}
.paper ol{padding:0;counter-reset:steps;font-size:15.5px;list-style:none}
.paper li{position:relative;counter-increment:steps;padding:0 0 0 36px;line-height:1.8;margin-bottom:14px}
.paper li::before{content:counter(steps);position:absolute;left:0;top:3px;border:1.3px solid #50555c;color:#32363b;width:21px;height:21px;font:600 13px/21px Arial,sans-serif;text-align:center;border-radius:50%}
.paper aside{display:flex;align-items:flex-start;gap:12px;padding:14px 19px;background:#f5f6f7;margin-top:22px;border-radius:4px;font-size:14px;line-height:1.75}
.paper aside .ico{margin-top:3px;color:#60646b}
.paper aside b{display:block;margin-bottom:3px}
.paper .index{margin-top:18px}
.paper .index a{display:flex;text-decoration:none;color:inherit;align-items:center;padding:10px 0;border-bottom:1px solid #dddfe1;font-size:15px}
.index span{margin-left:auto;color:#737881}
.paper .spec td:first-child{background:#f5f6f7;width:32%}
.paper .cover-block{height:452px;position:relative;overflow:hidden;background:#f2f2f1;margin:24px 0 38px;border-radius:3px}
.cover-block .product{width:485px;height:435px;right:85px}
.paper .cover-title{font:700 56px/1 Arial,sans-serif;letter-spacing:.06em;margin:20px 0}
.paper .cover-title span{font-weight:400;letter-spacing:0}
.paper .cover-sub{font-size:21px}
.paper .cover-line{height:5px;width:58px;background:#eb582f;margin-top:51px}
.chart{margin:16px 0 14px;border:1px solid #dcdfe2;padding:17px 23px}
.chart-row{display:flex;gap:15px;align-items:center;font-size:14px;margin:14px 0}
.chart-row b{width:124px}
.chart-row i{height:15px;background:#6b7887}
.chart-row strong{font:600 14px Arial,sans-serif}
.paper dl{margin:10px 0}
.paper dt{font-weight:700;line-height:1.6;border-top:1px solid #d5d8dd;padding-top:20px;margin-top:23px}
.paper dd{margin:9px 0 0;color:#41444b;font-size:15px}
</style>
</head>
<body>
<svg class="sprite" xmlns="http://www.w3.org/2000/svg" aria-hidden="true"><defs>
<linearGradient id="metal" x2=".94" y2=".25">
  <stop stop-color="#27292b"/><stop offset=".14" stop-color="#808283"/><stop offset=".29" stop-color="#414344"/><stop offset=".62" stop-color="#242526"/><stop offset=".86" stop-color="#3b3d3e"/><stop offset="1" stop-color="#131516"/>
</linearGradient>
<linearGradient id="band" x1=".08" y1="0" x2=".75" y2=".93">
  <stop stop-color="#141617"/><stop offset=".27" stop-color="#545657"/><stop offset=".63" stop-color="#292a2d"/><stop offset="1" stop-color="#131417"/>
</linearGradient>
<linearGradient id="pad" x1=".1" y1="0" x2=".55" y2=".97">
  <stop stop-color="#303233"/><stop offset=".14" stop-color="#555759"/><stop offset=".32" stop-color="#3c3d3e"/><stop offset=".77" stop-color="#1d1e21"/><stop offset="1" stop-color="#0e0f12"/>
</linearGradient>
<radialGradient id="foam" cx=".56" cy=".48" r=".58">
  <stop offset=".29" stop-color="#101114"/><stop offset=".57" stop-color="#191a1c"/><stop offset=".76" stop-color="#343638"/><stop offset=".88" stop-color="#262729"/><stop offset="1" stop-color="#111214"/>
</radialGradient>
<linearGradient id="rim" x1="0" y1="0" x2=".26" y2="1">
  <stop stop-color="#9c9e9d"/><stop offset=".13" stop-color="#55585b"/><stop offset=".35" stop-color="#26292b"/><stop offset=".85" stop-color="#141618"/><stop offset="1" stop-color="#383b3d"/>
</linearGradient>
<linearGradient id="face" x1=".15" y1=".04" x2=".8" y2=".94">
  <stop stop-color="#5d5f60"/><stop offset=".25" stop-color="#47494b"/><stop offset="1" stop-color="#212224"/>
</linearGradient>
<linearGradient id="edge" x1="0" y1="0" x2=".25" y2="1">
  <stop stop-color="#ccc"/><stop offset=".24" stop-color="#737475"/><stop offset=".5" stop-color="#28292a"/><stop offset=".86" stop-color="#101113"/><stop offset="1" stop-color="#454647"/>
</linearGradient>
<radialGradient id="shade">
  <stop stop-opacity=".22"/><stop offset="1" stop-opacity="0"/>
</radialGradient>
<pattern id="mesh" width="3" height="3" patternUnits="userSpaceOnUse">
  <circle cx=".8" cy=".8" r=".65" fill="#050507"/><circle cx="2.3" cy="2.3" r=".65" fill="#0a0a0c"/>
</pattern>
<symbol id="headphones" viewBox="0 0 300 270">
  <ellipse cx="152" cy="251" rx="146" ry="14" fill="url(#shade)" opacity=".48"/>
  <ellipse cx="185" cy="250" rx="79" ry="10" fill="url(#shade)" opacity=".58"/>
  <g transform="rotate(-22 87 171)">
    <rect x="34" y="119" width="83" height="113" rx="42" fill="url(#rim)" stroke="#181a1c"/>
    <ellipse cx="77" cy="175" rx="38" ry="58" fill="url(#band)" stroke="#101115"/>
    <path d="M80 119C46 133 50 219 83 230" fill="none" stroke="#141415" stroke-width="4"/>
    <path d="M93 117C42 119 43 229 92 232L106 232V117Z" fill="url(#pad)"/>
    <ellipse cx="102" cy="174.5" rx="40" ry="57.5" fill="url(#foam)" stroke="#19191b" stroke-width=".5"/>
    <ellipse cx="102" cy="174" rx="24" ry="40" fill="#0d0e0f"/>
    <ellipse cx="95" cy="177" rx="17" ry="35" fill="#232427"/>
    <ellipse cx="95" cy="177" rx="17" ry="35" fill="url(#mesh)"/>
    <path d="M68 154C76 108 122 103 137 152" fill="none" stroke="#888" opacity=".4"/>
  </g>
  <path d="M34 140C10 30 99 -6 170 17C230 36 259 83 255 142L231 143C224 54 169 30 114 41C65 51 59 94 68 133Z" fill="url(#band)" stroke="#0d0e0f"/>
  <path d="M42 116C42 62 68 20 135 25C180 29 214 57 225 99C204 44 150 31 116 41C80 48 61 76 64 113Z" fill="url(#pad)"/>
  <path d="M55 122C48 66 78 20 140 25C195 30 229 70 235 125" fill="none" stroke="#6a6c6c" opacity=".46"/>
  <path d="M39 129C22 32 106 -6 175 21C239 44 256 84 249 154" fill="none" stroke="url(#metal)" stroke-width="14"/>
  <path d="M32 110C30 26 120 -10 189 28C231 49 253 84 253 120" fill="none" stroke="#b9bcbe" opacity=".63"/>
  <g transform="rotate(-10 45 134)">
    <rect x="33" y="108" width="28" height="47" rx="5" fill="url(#metal)" stroke="#202123" stroke-width=".6"/>
    <path d="M34 116H60M34 120H60" stroke="#181a1b"/>
    <path d="M34 118H58" stroke="#ea7043" stroke-width="1.6"/>
    <rect x="37" y="147" width="6" height="15" rx="3" fill="#111"/>
  </g>
  <g transform="rotate(25 204 188)">
    <path d="M155 129L187 129V250H155C107 248 104 131 155 129Z" fill="url(#pad)" stroke="#212225" stroke-width=".7"/>
    <ellipse cx="166" cy="189" rx="41" ry="61" fill="url(#pad)"/>
    <path d="M154 131C111 145 119 245 159 249" stroke="#838587" stroke-width=".8" opacity=".36" fill="none"/>
    <path d="M164 130C122 147 127 235 165 249" stroke="#101214" opacity=".5" stroke-dasharray="1 1.3" fill="none"/>
    <ellipse cx="187" cy="189" rx="39" ry="60" fill="#101113"/>
    <path d="M184 130L219 130L219 248L181 248C141 245 136 133 184 130Z" fill="url(#rim)" stroke="#17181a" stroke-width=".7"/>
    <path d="M196 131C145 137 150 238 193 248" stroke="#151618" fill="none" stroke-width="1.6"/>
    <path d="M196 132C151 139 151 238 194 247" stroke="#696b6e" fill="none" stroke-width=".65"/>
    <ellipse cx="211" cy="189" rx="45" ry="60" fill="url(#rim)" stroke="#131418"/>
    <ellipse cx="215.5" cy="189" rx="42" ry="59" fill="url(#face)" stroke="url(#edge)" stroke-width="1.8"/>
    <ellipse cx="215.5" cy="189" rx="38" ry="54" fill="none" stroke="#a9acaf" stroke-width=".45" opacity=".48"/>
    <path d="M204 196L213 179H216L225 196H220L214.5 185L209 196ZM213 196L215.5 191L218 196Z" fill="#b4b6b6" opacity=".95"/>
    <rect x="160" y="213" width="9" height="18" rx="4.5" transform="rotate(-25 164 222)" fill="#151719"/>
    <rect x="160" y="213" width="6" height="16" rx="3" transform="rotate(-25 164 222)" fill="#5d5f60"/>
    <circle cx="179" cy="237" r="1.5" fill="#fa8754"/>
  </g>
  <g transform="rotate(10 248 115)">
    <rect x="226" y="96" width="34" height="60" rx="10" fill="url(#metal)" stroke="#1c1c1e" stroke-width="1"/>
    <path d="M226 106Q242 103 260 106M226 111Q242 108 260 111" stroke="#161719" stroke-width="1.5" fill="none"/>
    <path d="M226 108.5Q242 105.5 260 108.5" stroke="#ee723d" stroke-width="2.3" fill="none"/>
    <path d="M232 119V140" stroke="#868789" stroke-width=".6"/>
    <circle cx="245" cy="142" r="10" fill="url(#band)" stroke="#191a1b"/>
    <circle cx="245" cy="142" r="8.8" fill="url(#face)" stroke="#606264" stroke-width=".6"/>
  </g>
</symbol>
</defs></svg>

<article class="paper" id="p1">
  <div class="paper-head"><b class="aura">AURA</b><span>USER GUIDE　 /　 JA</span></div>
  <div class="cover-line"></div>
  <h1 class="cover-title">AURA <span>H1</span></h1>
  <p class="cover-sub">ワイヤレスヘッドホン　取扱説明書</p>
  <div class="cover-block"><svg class="product" aria-hidden="true"><use href="#headphones"/></svg></div>
  <h3>お使いになる前に</h3>
  <p>本書では、AURA H1 の基本操作や接続モードの選び方を紹介します。初めて使用するときは、本機を充電してから接続先の機器を登録してください。</p>
  <div class="page-footer"><span>サンプル文書　 /　 第 1 版</span><b>01</b></div>
</article>

<article class="paper" id="p2">
  <div class="paper-head"><b class="aura">AURA<em>H1</em></b><span>ワイヤレスヘッドホン　 /　 取扱説明書</span></div>
  <div class="lead">
    <div class="section-num">02</div>
    <h1>基本の操作</h1>
    <p>右側のイヤーカップに、電源ボタン、音量ボタン、モードボタンがあります。操作に応じて確認音が鳴ります。</p>
    <svg class="product" aria-hidden="true"><use href="#headphones"/></svg>
  </div>
  <h2>ボタンの使い方</h2>
  <table>
    <thead><tr><th>ボタン</th><th>操作</th><th>動作</th></tr></thead>
    <tbody>
      <tr><td>電源</td><td>2 秒間長押し</td><td>電源のオン・オフ</td></tr>
      <tr><td>音量 ＋ / −</td><td>1 回押す</td><td>音量の調整</td></tr>
      <tr><td>モード</td><td>1 回押す</td><td>接続モードの切り替え</td></tr>
      <tr><td>モード</td><td>2 秒間長押し</td><td>現在のモードの読み上げ</td></tr>
    </tbody>
  </table>
  <h2>目次</h2>
  <div class="index">
    <a href="#p3">接続モードの設定<span>03</span></a>
    <a href="#p4">バッテリーと充電<span>04</span></a>
    <a href="#p5">用語解説<span>05</span></a>
    <a href="#p6">主な仕様<span>06</span></a>
  </div>
  <div class="page-footer"><span>AURA H1　/　取扱説明書</span><b>02</b></div>
</article>

<article class="paper" id="p3">
  <div class="paper-head"><b class="aura">AURA<em>H1</em></b><span>ワイヤレスヘッドホン　 /　 取扱説明書</span></div>
  <div class="lead">
    <div class="section-num">03</div>
    <h1>接続モードの設定</h1>
    <p><span>接続モードによって、音声の遅延とバッテリーの持続時間が変わります。</span>用途に合わせて、3つのモードから選択してください。</p>
    <svg class="product" aria-hidden="true"><use href="#headphones"/></svg>
  </div>
  <h2>モードの比較</h2>
  <table class="modes">
    <thead><tr><th>接続モード</th><th>音声遅延</th><th>連続再生時間</th><th>おすすめの用途</th></tr></thead>
    <tbody>
      <tr><td><span style="color:#557299"><svg viewBox="0 0 24 24" aria-hidden="true" class="ico"><path d="M3 10v4m4.5-8v12M12 3v18m4.5-15v12m4.5-8v4"/></svg></span>標準モード</td><td>約 100 ms</td><td>約 30 時間</td><td>音楽・動画の視聴</td></tr>
      <tr><td><span style="color:#eb682d"><svg viewBox="0 0 24 24" aria-hidden="true" class="ico"><path d="M13.5 2 4 14h7l-1 8 10-13h-7.5Z"/></svg></span>低遅延モード</td><td>約 40 ms</td><td>約 18 時間</td><td>ゲーム・映像編集</td></tr>
      <tr><td><span style="color:#319265"><svg viewBox="0 0 24 24" aria-hidden="true" class="ico"><path d="M19.5 3C15 7 7 3 4.5 11a6.9 6.9 0 0 0 9.5 8c5.5-2 7.5-10 5.5-16ZM3 21l11-10"/></svg></span>省電力モード</td><td>約 200 ms</td><td>約 45 時間</td><td>移動中・長時間の使用</td></tr>
    </tbody>
  </table>
  <p class="note">※ 連続再生時間は、音量を 50% に設定した場合の目安です。</p>
  <h2>モードの切り替え方</h2>
  <ol>
    <li>本機の電源を入れ、接続先の機器とペアリングします。</li>
    <li>右側のイヤーカップにあるモードボタンを 1 回押します。</li>
    <li>押すたびに、標準 → 低遅延 → 省電力の順で切り替わります。<br>音声ガイダンスで、選択したモードを確認してください。</li>
  </ol>
  <aside><svg viewBox="0 0 24 24" aria-hidden="true" class="ico"><path d="M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM12 11v5m0-9h.01"/></svg><div><b>ヒント</b>電源を切っても、最後に選択した接続モードが記憶されます。現在の設定を確認するには、モードボタンを 2 秒間長押ししてください。</div></aside>
  <div class="page-footer"><span>AURA H1　/　取扱説明書</span><b>03</b></div>
</article>

<article class="paper" id="p4">
  <div class="paper-head"><b class="aura">AURA<em>H1</em></b><span>ワイヤレスヘッドホン　 /　 取扱説明書</span></div>
  <div class="lead compact">
    <div class="section-num">04</div>
    <h1>バッテリーと充電</h1>
    <p>充電ケースは不要です。付属の USB Type-C ケーブルを使って、本機の充電端子とお手持ちの USB 電源を接続します。</p>
  </div>
  <h2>連続再生時間の目安</h2>
  <div class="chart">
    <div class="chart-row"><b>標準モード</b><i style="width:225px;background:#637c9f"></i><strong>30 時間</strong></div>
    <div class="chart-row"><b>低遅延モード</b><i style="width:135px;background:#e97a44"></i><strong>18 時間</strong></div>
    <div class="chart-row"><b>省電力モード</b><i style="width:337.5px;background:#429374"></i><strong>45 時間</strong></div>
  </div>
  <p>音量 50% で連続再生した場合、最も長く使えるのは省電力モードです。使用する機器や周囲の電波環境によって、再生時間は変わります。</p>
  <h2>充電ランプの見方</h2>
  <table>
    <thead><tr><th>ランプ</th><th>状態</th><th>操作</th></tr></thead>
    <tbody>
      <tr><td>オレンジ点灯</td><td>充電中</td><td>そのまま充電を続けます。</td></tr>
      <tr><td>消灯</td><td>充電完了</td><td>ケーブルを取り外します。</td></tr>
    </tbody>
  </table>
  <aside><svg viewBox="0 0 24 24" aria-hidden="true" class="ico"><path d="M10.3 4.2 2.2 18A2 2 0 0 0 4 21h16a2 2 0 0 0 1.8-3L13.7 4.2a2 2 0 0 0-3.4 0ZM12 10v4m0 3h.01"/></svg><div><b>使用上の注意</b>充電中は、すべての接続モードで音声の再生とモードの切り替えができません。ケーブルを取り外してから電源を入れ直してください。</div></aside>
  <div class="page-footer"><span>AURA H1　/　取扱説明書</span><b>04</b></div>
</article>

<article class="paper" id="p5">
  <div class="paper-head"><b class="aura">AURA<em>H1</em></b><span>ワイヤレスヘッドホン　 /　 取扱説明書</span></div>
  <div class="lead compact">
    <div class="section-num">05</div><h1>用語解説</h1>
    <p>本書の設定表に登場する用語と、数値の読み方を説明します。</p>
  </div>
  <dl>
    <dt>音声遅延（レイテンシー）</dt>
    <dd>接続先の機器から音声を送ってから、ヘッドホンで音が聞こえるまでの時間です。単位は ms（ミリ秒）で、数値が小さいほど、画面の動きと音のずれが少なくなります。</dd>
    <dt>連続再生時間</dt>
    <dd>バッテリーが満充電の状態から、音声を途切れずに再生できる時間の目安です。本書の比較は、音量 50% の条件で行っています。</dd>
    <dt>低遅延モード</dt>
    <dd>音声データの送信間隔を短くして、音の遅れを抑えます。ゲームや映像編集に適していますが、標準モードよりも消費電力が増えます。</dd>
    <dt>省電力モード</dt>
    <dd>音声データをまとめて送ることで通信回数を減らします。電池は長持ちしますが、音声の遅延は大きくなります。</dd>
    <dt>ペアリング</dt>
    <dd>本機とスマートフォンなどを無線で接続するために、お互いの機器情報を登録する操作です。</dd>
  </dl>
  <div class="page-footer"><span>AURA H1　/　取扱説明書</span><b>05</b></div>
</article>

<article class="paper" id="p6">
  <div class="paper-head"><b class="aura">AURA<em>H1</em></b><span>ワイヤレスヘッドホン　 /　 取扱説明書</span></div>
  <div class="lead compact">
    <div class="section-num">06</div><h1>主な仕様</h1>
    <p>ワイヤレスヘッドホン　AURA H1</p>
  </div>
  <h2>本体</h2>
  <table class="spec">
    <tbody>
      <tr><td>型式</td><td>密閉型、オーバーイヤー</td></tr>
      <tr><td>質量</td><td>約 245 g</td></tr>
      <tr><td>充電端子</td><td>USB Type-C</td></tr>
      <tr><td>充電時間</td><td>約 2 時間</td></tr>
      <tr><td>連続再生時間</td><td>最大約 45 時間（省電力モード）</td></tr>
      <tr><td>通信距離</td><td>見通し約 10 m</td></tr>
      <tr><td>接続モード</td><td>標準、低遅延、省電力</td></tr>
    </tbody>
  </table>
  <h2>付属品</h2>
  <p>USB Type-C ケーブル（約 1 m）、キャリングケース、クイックスタートガイド、取扱説明書（本書）</p>
  <aside><svg viewBox="0 0 24 24" aria-hidden="true" class="ico"><path d="M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM12 11v5m0-9h.01"/></svg><div>この取扱説明書はビューアの操作確認用に作成した架空の文書です。実在する製品の仕様や測定結果を示すものではありません。</div></aside>
  <div class="page-footer"><span>AURA H1　/　取扱説明書</span><b>06</b></div>
</article>
</body>
</html>`

const browser = await launchChromium()
try {
  const page = await browser.newPage({ offline: true, locale: "ja-JP" })
  await page.setContent(manual)
  await page.pdf({
    path: "assets/manual.pdf",
    printBackground: true,
    preferCSSPageSize: true,
    outline: true,
  })
} finally {
  await browser.close()
}
