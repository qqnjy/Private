import { useEffect, useState } from 'react';
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts';
import { ExternalLink, RefreshCw, Send } from 'lucide-react';

const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api';
const fmt = (v) => (v == null ? '—' : v.toLocaleString('zh-TW'));
const md = (d) => (d ? d.slice(5).replace('-', '/') : '');

// 紅＝成長，綠＝衰退，與總覽儀表板同一套方向
const deltaClass = (v) =>
  v == null || v === 0 ? 'text-[var(--text-muted)]' : v > 0 ? 'text-red-500' : 'text-emerald-600';
const deltaText = (v) =>
  v == null ? '—' : v === 0 ? '±0' : `${v > 0 ? '▲' : '▼'} ${Math.abs(v)}`;

const LINE_COLORS = ['#c0392b', '#1f6fb2', '#d2a154', '#1e7e4f', '#8e44ad', '#5d7a8c'];

export default function AltAccounts() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [days, setDays] = useState(30);
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    (async () => {
      setLoading(true);
      setError('');
      try {
        const res = await fetch(`${API_BASE}/alts?days=${days}`, { signal: controller.signal });
        const payload = await res.json();
        if (!res.ok) throw new Error(payload.detail || '資料暫時無法載入');
        setData(payload);
      } catch (e) {
        if (e.name !== 'AbortError') setError(e.message || '資料暫時無法載入');
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    })();
    return () => controller.abort();
  }, [days, retry]);

  const card = 'bg-[var(--bg-card)] border border-[var(--border-color)] rounded-2xl';
  const accounts = data?.accounts || [];
  const dates = data?.dates || [];
  const total = accounts.reduce((s, a) => s + (a.followers || 0), 0);
  const totalDelta = accounts.reduce((s, a) => s + (a.change_1d || 0), 0);
  const hasHistory = dates.length > 1;

  const totalShares = accounts.reduce((s, a) => s + (a.shares || 0), 0);
  const newShares = accounts.reduce((s, a) => s + (a.new_shares || 0), 0);
  const hasShares = accounts.some((a) => a.shares != null);
  // 一篇爆掉就佔掉全部，所以排行榜跨帳號一起排，而不是各帳號取前幾名
  const topPosts = accounts
    .flatMap((a) => (a.top_posts || []).map((p) => ({ ...p, account: a.name })))
    .sort((x, y) => y.shares - x.shares)
    .slice(0, 8);

  // 六個帳號規模差到 40 倍，同一張圖只看得到最大的那條，所以改成各自一張小圖
  const chartData = dates.map((d, i) => {
    const row = { date: md(d) };
    accounts.forEach((a) => { row[a.handle] = a.series[i]?.followers ?? null; });
    return row;
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className="text-3xl font-bold text-[var(--text-primary)]">Threads 小號</h2>
          <p className="mt-2 text-[var(--text-secondary)]">
            六個小號的粉絲數、最近瀏覽次數與每篇貼文的分享（小飛機）數每天早上 8:00 自動記錄，
            與品牌帳號分開計算，不計入總覽的總粉絲數。
          </p>
        </div>
        <div className="flex items-center gap-3">
          <label className="text-sm text-[var(--text-secondary)]">
            區間
            <select
              value={days}
              onChange={(e) => setDays(Number(e.target.value))}
              className="ml-2 px-3 py-2 bg-[var(--bg-card)] border border-[var(--border-color)] rounded-xl text-[var(--text-primary)]"
            >
              <option value={14}>近 14 天</option>
              <option value={30}>近 30 天</option>
              <option value={90}>近 90 天</option>
            </select>
          </label>
          <button
            onClick={() => setRetry((r) => r + 1)}
            className="flex items-center gap-2 px-4 py-2 rounded-xl border border-[var(--border-color)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition"
          >
            <RefreshCw size={16} /> 重新整理
          </button>
        </div>
      </div>

      {error && (
        <div className={`${card} p-5 text-red-500`}>
          {error}
          <button onClick={() => setRetry((r) => r + 1)} className="ml-3 underline">重試</button>
        </div>
      )}

      {loading && !data && <div className={`${card} p-8 text-[var(--text-muted)]`}>載入中…</div>}

      {data && accounts.length === 0 && (
        <div className={`${card} p-8 text-[var(--text-muted)]`}>
          目前沒有標記為「小號」的追蹤對象。
        </div>
      )}

      {accounts.length > 0 && (
        <>
          <div className={`${card} p-5 flex flex-wrap items-baseline gap-x-8 gap-y-2`}>
            <div>
              <p className="text-sm text-[var(--text-secondary)]">六個小號合計</p>
              <p className="text-3xl font-black text-[var(--text-primary)]">{fmt(total)}</p>
            </div>
            <div>
              <p className="text-sm text-[var(--text-secondary)]">較前一日</p>
              <p className={`text-2xl font-bold ${deltaClass(hasHistory ? totalDelta : null)}`}>
                {hasHistory ? deltaText(totalDelta) : '—'}
              </p>
            </div>
            {hasShares && (
              <div className="pl-8 border-l border-[var(--border-color)]">
                <p className="text-sm text-[var(--text-secondary)] flex items-center gap-1.5">
                  <Send size={13} /> 分享（小飛機）合計
                </p>
                <p className="text-3xl font-black text-[var(--text-primary)]">
                  {fmt(totalShares)}
                  <span className={`ml-2 text-base font-bold ${deltaClass(hasHistory ? newShares : null)}`}>
                    {hasHistory ? `今日 ${deltaText(newShares)}` : ''}
                  </span>
                </p>
              </div>
            )}
            <div className="text-sm text-[var(--text-muted)]">
              最新資料日 {dates[dates.length - 1] || '—'}　｜　已累積 {dates.length} 天
            </div>
          </div>

          {!hasHistory && (
            <div className={`${card} p-5 text-[var(--text-secondary)]`}>
              目前只有第一天的數字，明天早上 8:00 的排程跑完之後才會出現變化量與走勢。
            </div>
          )}

          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {accounts.map((a, idx) => (
              <div key={a.id} className={`${card} p-5 space-y-3`}>
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <p className="font-bold text-[var(--text-primary)]">{a.name}</p>
                    <a
                      href={a.url}
                      target="_blank"
                      rel="noreferrer"
                      className="text-xs text-[var(--text-muted)] hover:text-[var(--accent)] inline-flex items-center gap-1"
                    >
                      @{a.handle} <ExternalLink size={11} />
                    </a>
                  </div>
                  <span className={`text-sm font-bold ${deltaClass(a.change_1d)}`}>
                    {deltaText(a.change_1d)}
                  </span>
                </div>

                <div className="flex items-baseline gap-3">
                  <span className="text-3xl font-black text-[var(--text-primary)]">{fmt(a.followers)}</span>
                  <span className="text-xs text-[var(--text-muted)]">位粉絲</span>
                  <span className={`text-xs font-semibold ml-auto ${deltaClass(a.change_7d)}`}>
                    7 日 {deltaText(a.change_7d)}
                  </span>
                </div>

                {a.shares != null && (
                  <div className="flex items-baseline gap-2 pt-1 border-t border-[var(--border-color)]">
                    <span className="text-xs text-[var(--text-secondary)] flex items-center gap-1">
                      <Send size={11} /> 分享
                    </span>
                    <span className="text-lg font-bold text-[var(--text-primary)]">{fmt(a.shares)}</span>
                    {a.new_shares != null && hasHistory && (
                      <span className={`text-xs font-semibold ${deltaClass(a.new_shares)}`}>
                        {deltaText(a.new_shares)}
                      </span>
                    )}
                    <span className="text-[11px] text-[var(--text-muted)] ml-auto">
                      {a.post_count} 篇 · 讚 {fmt(a.likes)} · 留言 {fmt(a.comments)}
                    </span>
                  </div>
                )}

                <div className="flex items-baseline gap-2 pt-1 border-t border-[var(--border-color)]">
                  <span className="text-xs text-[var(--text-secondary)]">最近瀏覽次數</span>
                  <span className="text-lg font-bold text-[var(--text-primary)]">{fmt(a.views)}</span>
                  {a.views_change != null && (
                    <span className={`text-xs font-semibold ${deltaClass(a.views_change)}`}>
                      {deltaText(a.views_change)}
                    </span>
                  )}
                  <span className="text-[11px] text-[var(--text-muted)] ml-auto">
                    {a.views_date ? `讀數 ${md(a.views_date)}` : '待補登'}
                  </span>
                </div>

                <div className="h-24">
                  {hasHistory ? (
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={chartData} margin={{ top: 5, right: 5, bottom: 0, left: -24 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="var(--border-color)" opacity={0.4} />
                        <XAxis dataKey="date" tick={{ fontSize: 10, fill: 'var(--text-muted)' }} interval="preserveStartEnd" />
                        <YAxis tick={{ fontSize: 10, fill: 'var(--text-muted)' }} domain={['dataMin - 1', 'dataMax + 1']} allowDecimals={false} />
                        <Tooltip
                          contentStyle={{ background: 'var(--bg-card)', border: '1px solid var(--border-color)', borderRadius: 12, fontSize: 12 }}
                          formatter={(v) => [fmt(v), '粉絲']}
                        />
                        <Line
                          type="monotone"
                          dataKey={a.handle}
                          stroke={LINE_COLORS[idx % LINE_COLORS.length]}
                          strokeWidth={2}
                          dot={false}
                          connectNulls
                        />
                      </LineChart>
                    </ResponsiveContainer>
                  ) : (
                    <div className="h-full flex items-center justify-center text-xs text-[var(--text-muted)]">
                      走勢需要兩天以上的資料
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>

          {topPosts.length > 0 && (
            <div className={`${card} overflow-hidden`}>
              <div className="px-5 py-4 border-b border-[var(--border-color)]">
                <h3 className="font-bold text-[var(--text-primary)]">分享最多的貼文</h3>
                <p className="text-xs text-[var(--text-muted)] mt-1">
                  六個帳號一起排。分享數是累計值，不是當日新增。
                </p>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="bg-[var(--bg-base)] text-[var(--text-secondary)]">
                      <th className="text-left px-4 py-3 font-semibold whitespace-nowrap">帳號</th>
                      <th className="text-left px-4 py-3 font-semibold">貼文</th>
                      <th className="text-right px-4 py-3 font-semibold whitespace-nowrap">分享</th>
                      <th className="text-right px-4 py-3 font-semibold whitespace-nowrap">讚</th>
                      <th className="text-right px-4 py-3 font-semibold whitespace-nowrap">留言</th>
                      <th className="text-right px-4 py-3 font-semibold whitespace-nowrap">轉發</th>
                    </tr>
                  </thead>
                  <tbody>
                    {topPosts.map((p) => (
                      <tr key={p.code} className="border-t border-[var(--border-color)]">
                        <td className="px-4 py-2.5 text-[var(--text-secondary)] whitespace-nowrap">{p.account}</td>
                        <td className="px-4 py-2.5 text-[var(--text-primary)] max-w-md">
                          <a href={p.url} target="_blank" rel="noreferrer"
                             className="hover:text-[var(--accent)] inline-flex items-start gap-1">
                            <span className="line-clamp-1">{p.excerpt || p.code}</span>
                            <ExternalLink size={11} className="mt-1 shrink-0" />
                          </a>
                        </td>
                        <td className="px-4 py-2.5 text-right font-bold text-red-500 whitespace-nowrap">{fmt(p.shares)}</td>
                        <td className="px-4 py-2.5 text-right text-[var(--text-secondary)] whitespace-nowrap">{fmt(p.likes)}</td>
                        <td className="px-4 py-2.5 text-right text-[var(--text-secondary)] whitespace-nowrap">{fmt(p.comments)}</td>
                        <td className="px-4 py-2.5 text-right text-[var(--text-secondary)] whitespace-nowrap">{fmt(p.reposts)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          <div className={`${card} overflow-hidden`}>
            <div className="px-5 py-4 border-b border-[var(--border-color)]">
              <h3 className="font-bold text-[var(--text-primary)]">每日明細</h3>
              <p className="text-xs text-[var(--text-muted)] mt-1">
                每格為當日粉絲數，括號為與前一日的差。空白代表當天沒抓到。分享為該日抓到的貼文累計分享數。
              </p>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="bg-[var(--bg-base)] text-[var(--text-secondary)]">
                    <th className="text-left px-4 py-3 font-semibold whitespace-nowrap">日期</th>
                    {accounts.map((a) => (
                      <th key={a.id} className="text-right px-4 py-3 font-semibold whitespace-nowrap">{a.name}</th>
                    ))}
                    <th className="text-right px-4 py-3 font-semibold whitespace-nowrap">合計</th>
                  </tr>
                </thead>
                <tbody>
                  {[...dates].reverse().map((d) => {
                    const i = dates.indexOf(d);
                    const dayTotal = accounts.reduce((s, a) => s + (a.series[i]?.followers || 0), 0);
                    const prevTotal = i > 0 ? accounts.reduce((s, a) => s + (a.series[i - 1]?.followers || 0), 0) : null;
                    return (
                      <tr key={d} className="border-t border-[var(--border-color)]">
                        <td className="px-4 py-2.5 text-[var(--text-secondary)] whitespace-nowrap">{d}</td>
                        {accounts.map((a) => {
                          const v = a.series[i]?.followers;
                          const p = i > 0 ? a.series[i - 1]?.followers : null;
                          const diff = v != null && p != null ? v - p : null;
                          return (
                            <td key={a.id} className="px-4 py-2.5 text-right whitespace-nowrap">
                              <span className="text-[var(--text-primary)] font-semibold">{fmt(v)}</span>
                              {diff != null && diff !== 0 && (
                                <span className={`ml-1.5 text-xs ${deltaClass(diff)}`}>
                                  ({diff > 0 ? '+' : ''}{diff})
                                </span>
                              )}
                              {a.series[i]?.views != null && (
                                <div className="text-[11px] text-[var(--text-muted)]">
                                  瀏覽 {fmt(a.series[i].views)}
                                </div>
                              )}
                              {a.series[i]?.posts != null && (
                                <div className="text-[11px] text-[var(--text-muted)]">
                                  分享 {fmt(a.series[i].posts.shares)}
                                  {i > 0 && a.series[i].posts.new_shares > 0 && (
                                    <span className="text-red-500 ml-1">
                                      (+{a.series[i].posts.new_shares})
                                    </span>
                                  )}
                                </div>
                              )}
                            </td>
                          );
                        })}
                        <td className="px-4 py-2.5 text-right whitespace-nowrap">
                          <span className="text-[var(--text-primary)] font-bold">{fmt(dayTotal)}</span>
                          {prevTotal != null && dayTotal - prevTotal !== 0 && (
                            <span className={`ml-1.5 text-xs ${deltaClass(dayTotal - prevTotal)}`}>
                              ({dayTotal - prevTotal > 0 ? '+' : ''}{dayTotal - prevTotal})
                            </span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          <p className="text-xs text-[var(--text-muted)]">
            ※「最近瀏覽次數」Threads 只對已登入的訪客顯示，排程靠 backend/data 裡存的登入 session 取得；
            session 過期時這欄會停止更新，粉絲數不受影響，重跑
            <code className="px-1 rounded bg-[var(--bg-base)]">python threads_login.py</code> 即可，
            用 <code className="px-1 rounded bg-[var(--bg-base)]">--check</code> 可確認還有沒有效。
            <br />
            ※ 瀏覽數超過 1 萬之後 Threads 只顯示到兩位有效數字（28萬、6.4萬），所以大帳號的單日變化看不出來，
            要跨過 1,000 的級距才會跳動；男女話題這種未滿 1 萬的才是精確值。
            手動補登仍可用 <code className="px-1 rounded bg-[var(--bg-base)]">python set_alt_views.py 海豹影片=28萬</code>。
            <br />
            ※ 分享數不需要登入就抓得到，session 過期也會繼續更新。但只看得到個人頁當下載入的那幾篇，
            更早的貼文滾出畫面後就不再更新，已經記錄的歷史不會消失。
            「今日新增」是逐篇比對前一次讀數算出來的，所以舊貼文掉出清單不會被誤判成衰退。
          </p>
        </>
      )}
    </div>
  );
}
