"use client";

import {Localized, useLocale} from '../../../../i18n/locale';
import {useEffect, useMemo, useState} from "react";
import {TrackerShell} from "../tracker-ui";
import SetupWall from "./terminal";
import {ShapeChart, money, type Bar, type Anchor} from "./shape-chart";
import EtfWatch, {type EtfWatchData} from "./etf-watch";

type Shape = {
  symbol:string; as_of:string; activity_rank:number; price:number; state:string; state_zh:string;
  shape_zh:string; explanation_zh:string; invalidation_price:number; chart:Bar[];
  bottom:{anchors:Anchor[]; zone_lower:number; zone_upper:number; confirmed_at:string};
  three_push:{anchors:Anchor[]; level:number; breakout_date:string|null}|null;
  liquidity:{dollar_volume:number; relative_volume:number|null};
};
type Picker = {
  version:string; as_of:string; rows:Shape[]; price_version:string;
  state_counts:Record<string,number>;
  universe:{eligible_covered_count:number; selected_activity_count:number; cached_common_count:number};
};
class PickerLoadError extends Error {}

export const turnover = (n:number, locale: "zh"|"en" = "zh")=>locale==="en"?`$${(n/(n>=1e9?1e9:1e6)).toLocaleString("en-US",{maximumFractionDigits:1})}${n>=1e9?"B":"M"}`:n>=1e8?`${(n/1e8).toFixed(1)} 亿美元`:`${(n/1e4).toFixed(0)} 万美元`;

export default function FavoritePatternPage() {
  const [data,setData]=useState<Picker|null>(null);
  const [etf,setEtf]=useState<EtfWatchData|null>(null);
  const [latest,setLatest]=useState<string|undefined>();
  const [error,setError]=useState("");
  const [attempt,setAttempt]=useState(0);
  useEffect(()=>{
    const controller=new AbortController();
    Promise.all([fetch("/daily-shape-picker.json",{cache:"no-store",signal:controller.signal}),fetch("/update-status.json",{cache:"no-store",signal:controller.signal})])
      .then(async responses=>{if(responses.some(r=>!r.ok))throw new PickerLoadError("形态数据暂时没有加载成功。");return Promise.all(responses.map(r=>r.json()))})
      .then(([picker,status])=>{
        if(picker.version!=="daily-shape-picker-v1"||!Array.isArray(picker.rows))throw new PickerLoadError("形态数据格式有误，正在等待完整更新。");
        if(picker.as_of!==status.source_latest_complete_date)throw new PickerLoadError(`形态数据仍停留在 ${picker.as_of}，尚未与最新收盘日同步。`);
        if(!controller.signal.aborted){setData(picker);setLatest(status.source_latest_complete_date);}
      }).catch(e=>{if(!controller.signal.aborted)setError(e instanceof PickerLoadError?e.message:"形态数据暂时无法读取，请重试。")});
    // The ETF watch is optional: if it is missing or malformed the stock setups still load.
    fetch("/etf-shape-watch.json",{cache:"no-store",signal:controller.signal}).then(r=>r.ok?r.json():null)
      .then(e=>{if(!controller.signal.aborted&&e?.version==="etf-shape-watch-v1"&&Array.isArray(e.rows))setEtf(e)}).catch(()=>{});
    return ()=>controller.abort();
  },[attempt]);
  return <DailyPatternView data={data} error={error} etf={etf} latest={latest} onRetry={()=>{setError("");setData(null);setAttempt(n=>n+1)}}/>;
}

export function DailyPatternView({data,error="",onRetry,etf=null,latest}: {data:Picker|null;error?:string;onRetry:()=>void;etf?:EtfWatchData|null;latest?:string}) {
  const {locale} = useLocale();
  const [query,setQuery]=useState("");
  const [group,setGroup]=useState("waiting");
  const [symbol,setSymbol]=useState("");
  const rows=useMemo(()=>data?.rows.filter(row=>(group==="waiting"?row.state==="waiting":row.state!=="waiting")&&row.symbol.toLowerCase().includes(query.trim().toLowerCase()))??[],[data,group,query]);
  const selected=rows.find(r=>r.symbol===symbol)??rows[0];
  // A chart in the wall opens that stock in the viewer: switch to its stage tab, select it, scroll there.
  const pick=(next:string,state:string)=>{setQuery("");setGroup(state==="waiting"?"waiting":"tracking");setSymbol(next);document.getElementById("shape-viewer")?.scrollIntoView({behavior:"smooth",block:"start"})};
  const waiting=data?.state_counts.waiting??0;
  const tracking=(data?.rows.length??0)-waiting;
  return <Localized><TrackerShell active="我最喜欢形态" title="我最喜欢形态" subtitle="从热门股票里，快速寻找短线机会。" description="聚焦日线回调形态，优先找底部已确认、尚未突破的股票，方便你进一步看图判断。" overview>
    {etf&&<EtfWatch data={etf} latest={latest}/>}
    {data&&!error&&<SetupWall asOf={data.as_of} rows={data.rows} counts={data.state_counts} covered={data.universe.eligible_covered_count} onPick={pick}/>}
    <div className="shapePicker" id="shape-viewer">
      {error?<div className="shapeMessage" role="alert"><p>{error}</p><button type="button" onClick={onRetry}>重新加载</button></div>:!data?<div className="shapeMessage" role="status">正在读取日线形态…</div>:<>
        {/* The wall above already shows the date, the stage counts and the scope. */}
        <div className="shapeControls"><div className="shapeTabs" aria-label="形态阶段"><button type="button" aria-pressed={group==="waiting"} onClick={()=>setGroup("waiting")}>等待突破 · {waiting}</button><button type="button" aria-pressed={group==="tracking"} onClick={()=>setGroup("tracking")}>已越线／后续跟踪 · {tracking}</button></div><label>找股票 <input aria-label="搜索股票代码" placeholder="例如 MSFT" value={query} onChange={e=>setQuery(e.target.value)}/></label></div>
        <p className="shapeCount" role="status">{rows.length?`显示 ${rows.length} 只股票 · 按成交金额排序`:"这个范围没有匹配的股票。"}</p>
        {selected?<div className="shapeWorkspace"><aside aria-label="形态候选股票">{rows.map(row=><button key={row.symbol} type="button" aria-pressed={selected.symbol===row.symbol} onClick={()=>setSymbol(row.symbol)}><span><b>{row.symbol}</b><small>{row.three_push?"三推回调＋多底":"多底支撑"}</small></span><span><b>{money(row.price)}</b><small>热度 #{row.activity_rank}</small></span></button>)}</aside>
          <article className="shapeDetail" key={selected.symbol}><header><div><small>日线形态 · {selected.as_of}</small><h2>{selected.symbol} · {selected.shape_zh}</h2></div><span className="shapeBadge">{selected.state_zh}</span></header>
            <p>{selected.explanation_zh}</p><p className="shapeScope">当日成交额 {turnover(selected.liquidity.dollar_volume,locale)}{selected.liquidity.relative_volume!=null?` · 成交量为此前20日均量的 ${selected.liquidity.relative_volume.toFixed(2)} 倍`:""}</p>
            <ShapeChart row={selected}/>
            <div className="shapeFacts"><div><small>最后一个底部确认于</small><b>{selected.bottom.confirmed_at}</b></div><div><small>支撑区下沿</small><b>{money(selected.invalidation_price)}</b></div><div><small>{selected.three_push?"当前下降趋势线":"形态"}</small><b>{selected.three_push?money(selected.three_push.level):"多底支撑"}</b></div></div>
            <details><summary>查看底部与三推的确认日期</summary><div className="shapeTableScroll"><table><thead><tr><th>转折</th><th>发生日</th><th>确认日</th><th>价格</th></tr></thead><tbody>{[{label:"底",anchors:selected.bottom.anchors},{label:"推",anchors:selected.three_push?.anchors??[]}].flatMap(g=>g.anchors.map((a,i)=><tr key={`${g.label}-${a.date}`}><td>{g.label}{i+1}</td><td>{a.date}</td><td>{a.confirmed_at}</td><td>{money(a.price)}</td></tr>))}</tbody></table></div><p>低点出现后，要等右侧两根日K收盘才确认。仅使用已经完成的日线。</p></details>
            <p className="shapeNote">这是形态观察，不是买入指令。底部已确认，之后仍可能跌破；收盘跌破支撑区下沿，当前结构会被排除。</p>
          </article></div>:<div className="shapeMessage">{query?"试试其他股票代码，或清空搜索。":"今天没有符合这一阶段的形态，等待下一次收盘更新。"}</div>}
      </>}
    </div>
  </TrackerShell></Localized>;
}
