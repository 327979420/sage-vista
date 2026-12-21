"use client";

import {Localized} from '../../../../i18n/locale';

// Shared by the stock setups and the ETF watch: a daily chart with the support zone, three-push line and turning points.
export type Bar = {date:string; open:number; high:number; low:number; close:number; volume:number};
export type Anchor = {date:string; confirmed_at:string; price:number};
export type ChartRow = {symbol:string; chart:Bar[]; bottom:{anchors:Anchor[]; zone_lower:number; zone_upper:number}; three_push:{anchors:Anchor[]; level:number}|null};
export const money = (n:number)=>`$${n.toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2})}`;

export function ShapeChart({row}:{row:ChartRow}) {
  const anchors = [...row.bottom.anchors,...(row.three_push?.anchors??[])];
  const first = row.chart.findIndex(bar=>anchors.some(a=>a.date===bar.date));
  const bars = row.chart.slice(Math.max(0,first-10));
  const width=1120,height=380;
  const minimum=Math.min(...bars.map(b=>b.low),row.bottom.zone_lower);
  const maximum=Math.max(...bars.map(b=>b.high),row.bottom.zone_upper);
  const spread=Math.max(maximum-minimum,.01),low=minimum-spread*.08,high=maximum+spread*.14;
  const x=(i:number)=>65+i/Math.max(1,bars.length-1)*(width-100);
  const y=(price:number)=>22+(high-price)/(high-low)*(height-65);
  const index=(day:string)=>bars.findIndex(b=>b.date===day);
  const line=row.three_push;
  return <Localized><div className="shapeChartFrame"><div className="shapeChartScroll"><svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`${row.symbol} 日线形态：底部确认与三推标注`}>
    {[0,1,2,3,4].map(step=>{const value=low+(high-low)*step/4;return <g key={step}><line x1="60" x2="1090" y1={y(value)} y2={y(value)} stroke="#e2e8f0"/><text x="5" y={y(value)+4}>{value.toFixed(2)}</text></g>})}
    <rect x="60" y={y(row.bottom.zone_upper)} width="1030" height={y(row.bottom.zone_lower)-y(row.bottom.zone_upper)} fill="#d1fae5" opacity=".65"/>
    {bars.map((b,i)=>{const color=b.close>=b.open?"#047857":"#dc2626";return <g key={b.date}><title>{`${b.date} 开 ${money(b.open)} 高 ${money(b.high)} 低 ${money(b.low)} 收 ${money(b.close)}`}</title><line x1={x(i)} x2={x(i)} y1={y(b.high)} y2={y(b.low)} stroke={color}/><rect x={x(i)-2.5} y={Math.min(y(b.open),y(b.close))} width="5" height={Math.max(1,Math.abs(y(b.open)-y(b.close)))} fill={color}/></g>})}
    {line&&<line x1={x(index(line.anchors[0].date))} y1={y(line.anchors[0].price)} x2={x(bars.length-1)} y2={y(line.level)} stroke="#7c3aed" strokeWidth="2"/>}
    {[{name:"底",points:row.bottom.anchors},{name:"推",points:line?.anchors??[]}].map(group=>group.points.map((a,i)=><g key={`${group.name}-${a.date}`}><circle cx={x(index(a.date))} cy={y(a.price)} r="5" fill="#1d4ed8"/><text x={x(index(a.date))} y={y(a.price)+(group.name==="底"?20:-12)} textAnchor="middle">{group.name}{i+1}</text>{group.name==="底"&&<path d={`M ${x(index(a.confirmed_at))-4} ${y(a.price)-10} l 4 -6 l 4 6 Z`} fill="#b45309"/>}</g>))}
    <text x="1080" y={y(row.bottom.zone_lower)+15} textAnchor="end">支撑区下沿 {money(row.bottom.zone_lower)}</text>
    <text x="65" y="375">{bars[0].date}</text><text x="1080" y="375" textAnchor="end">{bars.at(-1)?.date}</text>
  </svg></div><p className="shapeLegend">绿色区域：支撑区 · 紫线：三推下降线 · 蓝点：已确认转折 · 棕三角：底部确认日</p></div></Localized>;
}
