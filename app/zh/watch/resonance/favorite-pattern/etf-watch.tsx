"use client";

import {useState} from "react";
import {useLocale} from '../../../../i18n/locale';
import {ShapeChart, money, type ChartRow} from "./shape-chart";

// Top-down, as in the usual market → sector → stock routine: broad-market and sector ETFs sit above the stock setups.
type Point = {date:string; price:number};
type WeekBar = {date:string; open:number; high:number; low:number; close:number};
type Weekly = {stage:"none"|"pullback"|"trigger"|"broken"; week_end?:string; macd?:{hist:number; dif:number};
  pullback_pct?:number; pushes?:Point[]; bottoms?:Point[]; line_now?:number; last_bottom?:number; chart?:WeekBar[]};
type EtfRow = {group:"broad"|"sector"|"industry"; symbol:string; name_zh:string; name_en:string; unavailable?:boolean;
  state?:string; price?:number; invalidation_price?:number; notable?:boolean; weekly?:Weekly;
  favorite?:{stage_zh:string; match_count:number}} & Partial<Omit<ChartRow,"symbol">>;
export type EtfWatchData = {version:string; as_of:string; weekly_complete:boolean; rows:EtfRow[];
  counts:{weekly_pullback:number; weekly_trigger:number; daily_retest:number; unavailable:number}};

const GROUPS: [EtfRow["group"], string, string][] = [["broad","大盘","Broad market"],["sector","行业","Sectors"],["industry","细分行业","Industries"]];
const DAILY: Record<string,[string,string,string]> = {waiting:["等待突破","Waiting for breakout","wait"], above_line:["已越线","Above the line","up"],
  broken_out:["已突破","Broken out","up"], retest:["回踩中","Pulling back to the line","hot"],
  unconfirmed:["底部未确认","No confirmed bottom","off"], invalidated:["结构已破坏","Structure broken","off"], sweep_rejected:["深扫支撑区","Swept the support","off"]};
const WEEKLY: Record<string,[string,string,string]> = {pullback:["三推回调中","Three-push pullback","hot"],
  trigger:["回调中 · 零轴下金叉","Pullback · MACD cross under zero","hot"], broken:["已站上下降线","Above the push line","up"]};

function WeeklyChart({symbol, weekly}:{symbol:string; weekly:Weekly}) {
  const bars=weekly.chart??[], pushes=weekly.pushes??[], bottoms=weekly.bottoms??[];
  if(!bars.length||pushes.length<3)return null;
  const width=1120,height=340;
  const lowest=Math.min(...bottoms.map(b=>b.price));
  const minimum=Math.min(...bars.map(b=>b.low)), maximum=Math.max(...bars.map(b=>b.high));
  const spread=Math.max(maximum-minimum,.01), low=minimum-spread*.06, high=maximum+spread*.1;
  const x=(i:number)=>65+i/Math.max(1,bars.length-1)*(width-100);
  const y=(p:number)=>22+(high-p)/(high-low)*(height-60);
  const at=(day:string)=>bars.findIndex(b=>b.date===day);
  const a=at(pushes[0].date), c=at(pushes[2].date);
  const slope=(pushes[2].price-pushes[0].price)/Math.max(1,c-a), last=bars.length-1;
  return <div className="shapeChartFrame"><div className="shapeChartScroll"><svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`${symbol} weekly three-push pullback`}>
    {[0,1,2,3,4].map(s=>{const v=low+(high-low)*s/4;return <g key={s}><line x1="60" x2="1090" y1={y(v)} y2={y(v)} stroke="#e2e8f0"/><text x="5" y={y(v)+4}>{v.toFixed(2)}</text></g>})}
    <line x1="60" x2="1090" y1={y(lowest)} y2={y(lowest)} stroke="#059669" strokeDasharray="6 5"/>
    {bars.map((b,i)=>{const color=b.close>=b.open?"#047857":"#dc2626";return <g key={b.date}><title>{`${b.date} O ${money(b.open)} H ${money(b.high)} L ${money(b.low)} C ${money(b.close)}`}</title><line x1={x(i)} x2={x(i)} y1={y(b.high)} y2={y(b.low)} stroke={color}/><rect x={x(i)-2.5} y={Math.min(y(b.open),y(b.close))} width="5" height={Math.max(1,Math.abs(y(b.open)-y(b.close)))} fill={color}/></g>})}
    {a>=0&&<line x1={x(a)} y1={y(pushes[0].price)} x2={x(last)} y2={y(pushes[0].price+slope*(last-a))} stroke="#7c3aed" strokeWidth="2"/>}
    {pushes.map((p,i)=><g key={`p${p.date}`}><circle cx={x(at(p.date))} cy={y(p.price)} r="5" fill="#7c3aed"/><text x={x(at(p.date))} y={y(p.price)-11} textAnchor="middle">{`H${i+1}`}</text></g>)}
    {bottoms.map((p,i)=><g key={`b${p.date}`}><circle cx={x(at(p.date))} cy={y(p.price)} r="5" fill="#1d4ed8"/><text x={x(at(p.date))} y={y(p.price)+20} textAnchor="middle">{`L${i+1}`}</text></g>)}
    <text x="65" y="335">{bars[0].date}</text><text x="1080" y="335" textAnchor="end">{bars[last].date}</text>
  </svg></div></div>;
}

export default function EtfWatch({data, latest}:{data:EtfWatchData; latest?:string}) {
  const {locale} = useLocale(); const en = locale==="en";
  const live = data.rows.filter(r=>!r.unavailable);
  const notable = live.filter(r=>r.notable);
  const [symbol,setSymbol] = useState(notable[0]?.symbol ?? "");
  const selected = live.find(r=>r.symbol===symbol);
  const name = (r:EtfRow)=>en?r.name_en:r.name_zh;
  const list = (rows:EtfRow[])=>rows.length?rows.map(r=>r.symbol).join(" · "):(en?"None today":"今天没有");
  const pill = (map:Record<string,[string,string,string]>, key?:string, extra="")=>{const m=key?map[key]:undefined;return m?<span className={`etfPill ${m[2]}`}>{en?m[1]:m[0]}{extra}</span>:<span className="etfNone">—</span>};
  const weeklyPull = live.filter(r=>r.weekly?.stage==="pullback"||r.weekly?.stage==="trigger");
  return <section className="etfWatch shapePicker" aria-labelledby="etf-watch-title">
    <header className="etfHead"><div><h2 id="etf-watch-title">{en?"Market and sector ETFs":"大盘和行业 ETF"}</h2>
      <p>{en?"Market and sectors first, then stocks. Highlighted: a weekly three-push pullback or a daily pullback to the line.":"先看大盘和行业，再看个股。黄色 = 值得注意：周线三推回调，或日线回踩。"}</p></div>
      <small>{en?`Close of ${data.as_of}`:`${data.as_of} 收盘`}{latest&&latest!==data.as_of?(en?` · not yet updated to ${latest}`:` · 还没更新到 ${latest}`):""}</small></header>
    <div className="shapeSummary etfSummary">
      <div><small>{en?"Weekly three-push pullback":"周线三推回调中"}</small><strong>{weeklyPull.length}</strong><span>{list(weeklyPull)}</span></div>
      <div><small>{en?"Daily pullback to the line":"日线回踩"}</small><strong>{data.counts.daily_retest}</strong><span>{list(live.filter(r=>r.state==="retest"))}</span></div>
      <div><small>{en?"Weekly MACD cross under zero":"周线零轴下金叉"}</small><strong>{data.counts.weekly_trigger}</strong><span>{list(live.filter(r=>r.weekly?.stage==="trigger"))}</span></div>
    </div>
    <div className="shapeTableScroll"><table className="etfTable">
      <thead><tr><th>ETF</th><th>{en?"Daily three-push":"日线 三推回调"}</th><th>{en?"Weekly three-push":"周线 三推回调"}</th></tr></thead>
      {GROUPS.map(([g,zh,label])=>{const rows=data.rows.filter(r=>r.group===g);return <tbody key={g}>
        <tr className="etfGroup"><th colSpan={3} scope="colgroup">{en?label:zh} · {rows.length}</th></tr>
        {rows.map(r=>r.unavailable?<tr key={r.symbol}><td><b>{r.symbol}</b> <span>{name(r)}</span></td><td colSpan={2} className="etfNone">{en?"No price for this close":"这天没有价格"}</td></tr>:
          <tr key={r.symbol} className={`${r.notable?"notable":""} ${selected?.symbol===r.symbol?"picked":""}`}>
            <td><button type="button" aria-pressed={selected?.symbol===r.symbol} onClick={()=>{setSymbol(r.symbol);document.getElementById("etf-detail")?.scrollIntoView({behavior:"smooth",block:"start"})}}><b>{r.symbol}</b> <span>{name(r)}</span></button></td>
            <td>{pill(DAILY,r.state)}</td>
            <td>{pill(WEEKLY,r.weekly?.stage,r.weekly?.pullback_pct!=null&&r.weekly.stage!=="broken"?(en?` · ${r.weekly.pullback_pct}% off`:` · 回调 ${r.weekly.pullback_pct}%`):"")}</td>
          </tr>)}
      </tbody>})}
    </table></div>
    {selected?<article className="shapeDetail etfDetail" id="etf-detail" key={selected.symbol}>
      <header><div><small>{en?`Close of ${data.as_of}`:`${data.as_of} 收盘`}</small><h2>{selected.symbol} · {name(selected)}</h2></div>{selected.price!=null&&<span className="shapeBadge">{money(selected.price)}</span>}</header>
      {selected.weekly&&selected.weekly.stage!=="none"&&<>
        <h3>{en?"Weekly":"周线"} · {pill(WEEKLY,selected.weekly.stage)}</h3>
        <div className="shapeFacts">
          <div><small>{en?"Pullback from the first push":"从第一推回调"}</small><b>{selected.weekly.pullback_pct}%</b></div>
          <div><small>{en?"Push line this week":"本周下降线"}</small><b>{selected.weekly.line_now!=null?money(selected.weekly.line_now):"—"}</b></div>
          <div><small>{en?"Weekly MACD histogram":"周线 MACD 柱"}</small><b>{selected.weekly.macd?.hist.toFixed(2)}</b></div>
        </div>
        <WeeklyChart symbol={selected.symbol} weekly={selected.weekly}/>
        <p className="shapeLegend">{en?"Purple: three-push line through H1–H3 · blue: weekly bottoms L1… · dashed green: lowest bottom":"紫线：三推下降线（H1–H3）· 蓝点：周线底部 · 绿色虚线：最低的底"}</p>
      </>}
      {selected.chart&&selected.bottom?<>
        <h3>{en?"Daily":"日线"} · {pill(DAILY,selected.state)}</h3>
        <ShapeChart row={selected as ChartRow}/>
      </>:<p className="shapeScope">{en?"No confirmed daily bottom.":"日线底部未确认。"}</p>}
      {selected.favorite&&<p className="shapeScope">{en?`Favourite-pattern checks: ${selected.favorite.match_count}/4`:`最爱形态四项：${selected.favorite.match_count}/4 · ${selected.favorite.stage_zh}`}</p>}
      <p className="shapeNote">{en?"Observation only, not a buy instruction. ETFs never enter the 3W record or the paper account.":"只观察，不是买入指令。ETF 不进 3W 记录，也不进模拟账户。"}</p>
    </article>:<p className="shapeScope">{en?"Pick an ETF to see its charts.":"点一只 ETF 看图。"}</p>}
  </section>;
}
