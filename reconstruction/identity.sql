CREATE OR REPLACE TABLE pcts AS
select channel,doc,min(try_cast(pct_371_date as date)) entry_371,
 count(distinct try_cast(pct_371_date as date)) entry_candidates,
 min(try_cast(published_or_filed_date as date)) filter(where lower(pct_doc_type) in ('wo_filing','wo_filed','pct_filing','pct_filed','pct_application')) int_filed,
 count(distinct try_cast(published_or_filed_date as date)) filter(where lower(pct_doc_type) in ('wo_filing','wo_filed','pct_filing','pct_filed','pct_application')) int_candidates,
 string_agg(distinct pct_doc_type,'|' order by pct_doc_type) pct_types
 from (select 'P' channel,pgpub_id doc,pct_371_date,pct_doc_type,published_or_filed_date from pg_pct_data
 union all select 'G',patent_id,pct_371_date,pct_doc_type,published_or_filed_date from g_pct_data) group by 1,2;

CREATE OR REPLACE TABLE events AS
with src as (
 select 'P' channel,pgpub_id doc,application_id app,try_cast(filing_date as date) raw_filed,try_cast(published_date as date) issued,wipo_kind kind,
 null::varchar withdrawn,filing_type,filename
 from pg_published_application where patent_type='utility' and wipo_kind in ('A1','A2','A9')
 union all select 'G',g.patent_id,a.application_id,try_cast(a.filing_date as date),try_cast(g.patent_date as date),g.wipo_kind,g.withdrawn,null,g.filename
 from g_patent g join g_application a on a.patent_id=g.patent_id where g.patent_type='utility')
 select src.*,coalesce(w.flag='W',false) authority_w,entry_371,entry_candidates,int_filed,int_candidates,pct_types,
 case when int_candidates=1 and (raw_filed in (entry_371,int_filed) or raw_filed is null) then int_filed else raw_filed end candidate_filed,
 case when int_candidates=1 and (raw_filed in (entry_371,int_filed) or raw_filed is null) then 'document_pct_filing' when raw_filed is not null then 'bibliographic_filing' end date_source,
 case when channel='G' then withdrawn='0' when kind='A1' then true else false end arrival_eligible
 from src left join pcts using(channel,doc)
 left join (select 'G' channel,ltrim(substr(doc,3),'0') doc,issued,max(flag) flag from authority_grant group by all
 union all select 'P',substr(doc,3),issued,max(flag) from authority_pub group by all) w using(channel,doc,issued)
 where issued is not null and issued<=date '2025-12-31';

CREATE OR REPLACE TABLE app_all AS
select app,count(distinct candidate_filed) n_dates,count(distinct raw_filed) raw_date_count,
 min(candidate_filed) filed,min(issued) filter(where channel='P') first_pub,min(issued) filter(where channel='G') first_grant,
 count(*) filter(where channel='P') n_publications,count(*) filter(where channel='G') n_grants,
 min(doc order by issued,doc) filter(where channel='P') first_pub_doc,min(doc order by issued,doc) filter(where channel='G') first_grant_doc,
 bool_or(authority_w) authority_w_any,bool_or(pct_types is not null) pct_document_evidence,
 min(entry_371) filter(where entry_candidates=1) entry_371,
 count(distinct entry_371) entry_count,bool_or(date_source='document_pct_filing') evidence_date_resolution,
 bool_or(entry_371=raw_filed and date_source is distinct from 'document_pct_filing') possible_entry_date_as_filing,
 bool_or(int_candidates>1) ambiguous_int_date
 from events where arrival_eligible and regexp_full_match(app,'[0-9]{8}') group by app;

CREATE OR REPLACE TABLE pair_date_proof AS
with evidence as (
 select distinct p.app,p.int_filed,p.entry_371,p.doc pub_doc,g.doc grant_doc
 from pg_granted_pgpubs_crosswalk x join events p on p.channel='P' and p.doc=x.pgpub_id and p.app=x.application_id
 join events g on g.channel='G' and g.doc=x.patent_id and g.app=p.app
 where p.int_candidates=1 and p.entry_candidates=1 and p.int_filed=p.raw_filed and p.entry_371=g.raw_filed and p.int_filed<p.entry_371
 ), winners as (
 select app,min(int_filed) int_filed,min(entry_371) entry_371,min(pub_doc) pub_doc,min(grant_doc) grant_doc from evidence group by app
 having count(distinct int_filed)=1 and count(distinct entry_371)=1)
 select w.* from winners w join app_all a using(app) where a.raw_date_count>1 and not exists(
 select 1 from events e where e.app=w.app and e.arrival_eligible and e.candidate_filed is not null
 and e.candidate_filed not in (w.int_filed,w.entry_371));

update app_all a set filed=p.int_filed,n_dates=1,evidence_date_resolution=true,
 possible_entry_date_as_filing=false from pair_date_proof p where a.app=p.app and not a.ambiguous_int_date;

CREATE OR REPLACE TABLE applications AS
select *,year(filed) cohort,least(first_pub,first_grant) first_visible,
 if(evidence_date_resolution,'document_pct_filing','bibliographic_consensus') policy_date_source
 from app_all where n_dates=1 and not coalesce(possible_entry_date_as_filing,false) and not coalesce(ambiguous_int_date,false)
 and filed between '2005-01-01' and '2025-12-31' and least(first_pub,first_grant)>=filed;
