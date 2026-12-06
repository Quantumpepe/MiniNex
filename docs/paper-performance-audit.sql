-- Operator-only SELECT. Never join old trades to current session preferences.
-- All historical modes are unknown unless recorded on the event itself.
WITH events AS (
 SELECT asset,occurred_at,event_json FROM mininex_user_paper_trades
 UNION ALL SELECT asset,occurred_at,event_json FROM mininex_extra_paper_trades
), sales AS (
 SELECT *, CASE WHEN event_json->>'realized_net_profit' ~ '^-?[0-9]+([.][0-9]+)?$'
 THEN (event_json->>'realized_net_profit')::numeric END AS pnl FROM events
 WHERE event_json->>'kind'='PAPER_SELL' AND event_json->'real_trade'='false'::jsonb
) SELECT asset,count(*) AS sales,count(pnl) AS valid_pnl,
 count(*) FILTER (WHERE pnl>0) AS wins,count(*) FILTER (WHERE pnl<0) AS losses,
 sum(pnl)::text AS paper_net_before_performance_fee,
 sum(CASE WHEN pnl IS NOT NULL THEN greatest(pnl,0)*0.05 END)::text AS hypothetical_5pct_fee,
 sum(pnl-greatest(pnl,0)*0.05)::text AS hypothetical_net_after_fee,
 min(occurred_at) AS first_sale,max(occurred_at) AS last_sale,
 count(*) FILTER (WHERE event_json->'decision_context'->>'schema' = '1'
   AND event_json->'decision_context'->>'scope' = 'PAPER_AUTOMATIC_DECISION'
   AND event_json->'decision_context'->>'mode' IN ('LONG','SPOT_SHORT','AUTO')
   AND event_json->'decision_context'->>'horizon' IN ('5m','15m','1h','24h')) AS mode_tagged_sales
 FROM sales GROUP BY asset ORDER BY asset;
