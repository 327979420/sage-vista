import assert from 'node:assert/strict';
import test from 'node:test';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {loadTs} from './helpers/load-ts.mjs';
import {fixture} from './helpers/public-fixture.mjs';
const {LocaleProvider}=loadTs('app/i18n/locale.tsx');
const picker=loadTs('app/zh/watch/resonance/favorite-pattern/view.tsx');
const {default:EtfWatch}=loadTs('app/zh/watch/resonance/favorite-pattern/etf-watch.tsx');
const patterns=fixture('daily-shape-picker');
const render=(component,props,locale='en')=>renderToStaticMarkup(React.createElement(LocaleProvider,{initialLocale:locale},React.createElement(component,props)));
const visible=html=>html.replace(/<[^>]*>/g,'');

// One notable ETF built from a frozen picker row (daily facts) plus a weekly three-push structure over its own bars.
const base=patterns.rows.find(r=>r.chart&&r.three_push);
const bars=base.chart.slice(-60);
const weekly={stage:'pullback',week_end:bars.at(-1).date,macd:{hist:-0.42,dif:-1.1},pullback_pct:15.8,line_now:bars.at(-1).close*1.05,last_bottom:bars[50].low,
 pushes:[0,15,30].map(i=>({date:bars[i].date,price:bars[i].high})),bottoms:[8,22,50].map(i=>({date:bars[i].date,price:bars[i].low})),chart:bars};
const notable={...base,group:'broad',symbol:'IWM',name_zh:'罗素2000',name_en:'Russell 2000',favorite:{stage:'watch',stage_zh:'观察',match_count:2},weekly,notable:true};
const quiet={group:'sector',symbol:'XLK',name_zh:'科技',name_en:'Technology',state:'waiting',price:300,weekly:{stage:'none'},notable:false};
const missing={group:'industry',symbol:'SMH',name_zh:'半导体',name_en:'Semiconductors',unavailable:true,reason:'no_price_for_as_of'};
const etf={version:'etf-shape-watch-v1',as_of:patterns.as_of,weekly_complete:true,rows:[notable,quiet,missing],counts:{weekly_pullback:1,weekly_trigger:0,daily_retest:0,unavailable:1}};

test('ETF watch renders English names and states with no Chinese left',()=>{
 const en=render(EtfWatch,{data:etf,latest:patterns.as_of}),zh=render(EtfWatch,{data:etf,latest:patterns.as_of},'zh');
 assert.doesNotMatch(visible(en),/[\u3400-\u9fff]/);
 for(const m of en.matchAll(/(?:aria-label|title)="([^"]*)"/g))assert.doesNotMatch(m[1],/[\u3400-\u9fff]/);
 assert.match(en,/Russell 2000/);assert.match(en,/Three-push pullback/);assert.match(en,/No price for this close/);
 assert.match(zh,/三推回调中/);assert.match(zh,/这天没有价格/);
 // The notable ETF opens first with both charts; the same numbers show in both languages.
 assert.match(en,/IWM weekly three-push pullback/);assert.ok(en.includes(`${base.symbol} `)||en.includes('<svg'));
 const svgs=html=>(html.match(/<svg/g)||[]).length;assert.equal(svgs(en),2);assert.equal(svgs(en),svgs(zh));
 const numbers=html=>[...visible(html).matchAll(/\d+(?:\.\d+)?%|\$[\d,.]+/g)].map(m=>m[0]);assert.deepEqual(numbers(en),numbers(zh));
 assert.match(en,/never enter the 3W record/);
});

test('a stale ETF file says so, and the stock setups never depend on it',()=>{
 const later='2099-01-02';
 assert.match(render(EtfWatch,{data:etf,latest:later}),new RegExp(`not yet updated to ${later}`));
 const without=render(picker.DailyPatternView,{data:patterns,onRetry:()=>{}});
 const withEtf=render(picker.DailyPatternView,{data:patterns,etf,latest:patterns.as_of,onRetry:()=>{}});
 assert.doesNotMatch(without,/etfWatch/);
 // Taking the ETF section out leaves the stock page unchanged, and the section sits above the stock setups.
 const section=withEtf.match(/<section class="etfWatch[\s\S]*?<\/section>/);
 assert.ok(section);assert.equal(withEtf.replace(section[0],''),without);
 assert.ok(without.slice(section.index).includes(patterns.rows[0].symbol));
});
