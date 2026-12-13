"""Construct historical snapshots, fixed maturity panels and analytical exports."""


def build_panels(c, registry, data):
    def table(name, query):
        c.execute(f"CREATE OR REPLACE TABLE {name} AS {query}")

    def save(name, query):
        path = data / name
        if path.suffix == ".parquet":
            c.sql(query).write_parquet(str(path), compression="zstd")
        else:
            c.sql(query).write_csv(str(path), header=True)

    def zero(name, query):
        if count := c.execute(query).fetchone()[0]:
            raise ValueError(f"{name}: {count:,} inconsistent records")

    c.execute("""create or replace macro qage(y,dt) as greatest(0,date_diff('quarter',make_date(y,12,31),dt));
    create or replace macro cutoff(y,age) as last_day(make_date(y,12,1)+age*interval '3 months')""")
    table('eligible',"select * from label_events where arrival_eligible")
    table('anchors',"""select app,channel,doc,issued,candidate_filed,year(candidate_filed) cohort,field,original_field
    from eligible where candidate_filed<=issued
    qualify row_number() over(partition by app order by issued,channel desc,doc)=1""")
    zero('use of later anchor',"""select count(*) from anchors a where exists
    (select 1 from eligible e where a.app=e.app and e.candidate_filed<=e.issued and e.issued<a.issued)""")
    table('historical_states',"""select f.app,f.cohort,f.issued anchor_issue,f.candidate_filed anchor_filed,
     f.field frozen,f.original_field original_frozen,qage(f.cohort,e.issued) age,
     max(e.issued) last_issue,last(e.field order by e.issued,e.channel desc,e.doc) latest,
     bool_or(e.candidate_filed<>f.candidate_filed) date_disagreement
     from anchors f join eligible e using(app)
     where f.cohort between 2005 and 2025 and e.issued>=f.issued
     and e.issued<=make_date(f.cohort+10,12,31)
     group by all""")
    zero('S4 temporal boundary',"""select count(*) from historical_states where last_issue>cutoff(cohort,age)
     or anchor_issue>last_issue or anchor_issue<anchor_filed or cutoff(cohort,age)>date '2025-12-31'""")
    zero('S4 anchor identity',"""select count(*) from (select app,cohort from anchors where cohort between 2005 and 2025 and issued<=make_date(cohort+10,12,31)
     except select app,cohort from historical_states)""")
    table('ret_states',"""with q as (
     select a.app,a.cohort,qage(a.cohort,e.issued) age,
     first(e.field order by e.issued,e.channel desc,e.doc) first_label,
     first(e.original_field order by e.issued,e.channel desc,e.doc) first_original,
     last(e.field order by e.issued,e.channel desc,e.doc) latest,max(e.issued) max_issue
     from applications a join eligible e using(app) where e.issued<=make_date(a.cohort+10,12,31)
     group by all)
     select *,first_value(first_label) over(partition by app order by age) frozen,
     first_value(first_original) over(partition by app order by age) original_frozen
     from q""")
    zero('retrospective time boundary',"select count(*) from ret_states where max_issue>cutoff(cohort,age)")
    table('app_base',"""select a.app,a.cohort,qage(a.cohort,a.first_visible) first_age,qage(a.cohort,a.first_grant) grant_age,
     qage(a.cohort,a.first_pub) pub_age, r.frozen,r.original_frozen
     from applications a join ret_states r on a.app=r.app and qage(a.cohort,a.first_visible)=r.age
     where a.first_visible<=make_date(a.cohort+10,12,31)""".replace('qage(a.cohort,a.first_grant)','case when a.first_grant is not null then qage(a.cohort,a.first_grant) end')
     .replace('qage(a.cohort,a.first_pub)','case when a.first_pub is not null then qage(a.cohort,a.first_pub) end'))
    zero('life key uniqueness',"select count(*)-count(distinct app) from app_base")
    zero('G subset with valid event age',"select count(*) from app_base where grant_age<first_age or pub_age<first_age")
    save('maturity_lifecycle.parquet',"""select b.*,a.filed,a.first_visible,a.first_pub,a.first_grant,a.policy_date_source
    from app_base b join applications a using(app)""")
    table('maturity_counts_file',"""with y as (select b.*,h from app_base b cross join range(1,11) t(h) where cohort+h<=2025 and first_age<=4*h)
    select h,cohort,'A' population,frozen field,count(*) n from y group by all
    union all select h,cohort,'G',frozen,count(*) from y where grant_age<=4*h group by all""")
    save('maturity_counts.parquet', 'select * from maturity_counts_file')
    save('maturity_channel_flow.csv',"""select h,cohort,count(*) filter(where first_age<=4*h) a,
    count(*) filter(where grant_age<=4*h) g,count(*) filter(where pub_age<=4*h) p,
    count(*) filter(where grant_age<=4*h and pub_age<=4*h) both_channels,
    count(*) filter(where pub_age<=4*h and (grant_age is null or grant_age>4*h)) public_only,
    count(*) filter(where grant_age<=4*h and (pub_age is null or pub_age>4*h)) grant_only
    from app_base cross join range(1,11) t(h) where cohort+h<=2025 group by all order by h,cohort""")
    def flows(state,output,age_limit):
        table('flow_temp',f"""with x as (
          select *,lag(field) over(partition by app,layer,policy order by age) previous_field from ({state}))
          ,z as (select cohort,age,layer,policy,field,previous_field is null added,previous_field is not null inward,false outward
           from x where previous_field is distinct from field
           union all select cohort,age,layer,policy,previous_field,false,false,true from x
           where previous_field is not null and field<>previous_field)
          select cohort,age,layer,policy,field,sum(added::int)::bigint arrivals,sum(inward::int)::bigint transfer_in,
          sum(outward::int)::bigint transfer_out from z group by all""")
        table('panel_temp',f"""with keys as (select distinct cohort,layer,policy,field from flow_temp), m as (
          select cohort,age,layer,policy,field,cutoff(cohort,age) cutoff,
          coalesce(arrivals,0) arrivals,coalesce(transfer_in,0) transfer_in,coalesce(transfer_out,0) transfer_out
          from keys cross join range({age_limit+1}) r(age) left join flow_temp using(cohort,age,layer,policy,field)
          where cutoff(cohort,age)<=date '2025-12-31')
          select *,sum(arrivals+transfer_in-transfer_out) over(partition by cohort,layer,policy,field order by age)::bigint n from m""")
        zero(output+' ledger',"""select count(*) from panel_temp where n<0 or transfer_in<0 or transfer_out<0""")
        zero(output+' transfers',"""select count(*) from (select cohort,age,layer,policy from panel_temp group by all
          having sum(transfer_in)<>sum(transfer_out))""")
    flows("""select app,cohort,age,'S4' AS layer,'latest' AS policy,latest AS field from historical_states
     union all select app,cohort,age,'S4','frozen',frozen from historical_states qualify row_number() over(partition by app order by age)=1
     union all select app,cohort,age,'S4','original_frozen',original_frozen from historical_states qualify row_number() over(partition by app order by age)=1""",
     'S4_quarter_panel',40)
    table('s4_quarter_panel', 'select * from panel_temp')
    zero('S4 inventory by cohort-quarter',"""with a as (select b.cohort,q.age,count(*) n
     from anchors b cross join range(41) q(age) where cohort between 2005 and 2025
     and cutoff(cohort,age)<=date '2025-12-31' and issued<=cutoff(cohort,age) group by 1,2),
     b as (select cohort,age,sum(n) n from panel_temp where policy='frozen' group by 1,2)
     select count(*) from a full join b using(cohort,age) where coalesce(a.n,0)<>coalesce(b.n,0)""")
    c.execute("create or replace table stable_classes as select class3 from read_csv(?, all_varchar=true) where status='stable_on_observed_scope'", [str(registry)])
    for h in (7,):
        table('targets',f"""select a.*,last(r.latest order by r.age) fixed
          from app_base a join ret_states r using(app,cohort)
          where cohort+{h}<=2025 and first_age<=4*{h} and r.age<=4*{h} group by all""")
        flows(f"""with r as (select s.*,t.grant_age ga from ret_states s join targets t using(app,cohort)),
          stable as (select * from targets where grant_age<=4*{h} and fixed in(select class3 from stable_classes)
           and frozen in(select class3 from stable_classes))
          select app,cohort,age,'A' AS layer,'latest' AS policy,latest AS field from r
          union all select app,cohort,first_age,'A','frozen',frozen from targets
          union all select app,cohort,age,'S3','latest',latest from r where ga<=4*{h}
          union all select app,cohort,first_age,'S3','frozen',frozen from targets where grant_age<=4*{h}
          union all select app,cohort,first_age,'S2','fixed',fixed from targets where grant_age<=4*{h}
          union all select app,cohort,grant_age,'S1','fixed',fixed from targets where grant_age<=4*{h}
          union all select app,cohort,grant_age,'G_auth','frozen',frozen from targets where grant_age<=4*{h}
          union all select app,cohort,first_age,'S3_stable','frozen',frozen from stable
          union all select app,cohort,first_age,'S2_stable','fixed',fixed from stable""",f'diagnostic_H{h}',max(24,4*h))
        zero(f'H{h} layer nesting',"""with a as (select cohort,age,
          sum(n) filter(where layer='S1') s1,sum(n) filter(where layer='S2') s2,
          sum(n) filter(where layer='S3' and policy='frozen') s3,sum(n) filter(where layer='S3' and policy='latest') s3_latest,
          sum(n) filter(where layer='A' and policy='frozen') aa,sum(n) filter(where layer='A' and policy='latest') a_latest,
          sum(n) filter(where layer='S2_stable') sta2,sum(n) filter(where layer='S3_stable') sta3
          from panel_temp group by all)
          select count(*) from a where coalesce(s1,0)>coalesce(s2,0)
          or coalesce(s2,0)<>coalesce(s3,0) or coalesce(s3,0)<>coalesce(s3_latest,0)
          or coalesce(aa,0)<>coalesce(a_latest,0) or coalesce(s3,0)>coalesce(aa,0)
          or coalesce(sta2,0)<>coalesce(sta3,0)""")
        if h == 7:
            table('diagnostic_h7', 'select * from panel_temp')
        zero(f'H{h} maturity stock',f"""with panel as (select cohort,'A' population,field,n
            from panel_temp where layer='A' and policy='frozen' and age=4*{h} and n>0
          union all select cohort,'G',field,n from panel_temp where layer='S3' and policy='frozen' and age=4*{h} and n>0),
          labels as (select cohort,population,field,n from maturity_counts_file where h={h})
          select count(*) from panel full join labels using(cohort,population,field)
          where panel.n is distinct from labels.n""")

    keys = "cohort, age, layer, policy, field, arrivals, transfer_in, transfer_out, n"
    save("historical_panel.parquet", f"""
        SELECT {keys} FROM s4_quarter_panel
        WHERE cohort BETWEEN 2005 AND 2018 AND age<=28 AND policy IN ('frozen','latest')
    """)
    save("historical_states.parquet", """
        SELECT app, cohort, anchor_issue, anchor_filed candidate_filed, frozen,
            age, last_issue latest_issue, latest
        FROM historical_states WHERE cohort BETWEEN 2005 AND 2018 AND age<=28
    """)
    table("formal_applications", """
        WITH life AS (SELECT * FROM app_base WHERE cohort BETWEEN 2005 AND 2018)
        SELECT a.app, a.cohort, a.first_age,
            CASE WHEN a.grant_age<=4*h THEN a.grant_age END grant_age,
            CASE WHEN a.pub_age<=4*h THEN a.pub_age END pub_age, a.frozen, h,
            last(r.latest ORDER BY r.age) fixed
        FROM life a JOIN ret_states r USING(app,cohort) CROSS JOIN (VALUES (5),(7),(8),(10)) hs(h)
        WHERE a.cohort+h<=2025 AND r.age<=4*h AND a.first_age<=4*h
        GROUP BY ALL
    """)
    save("formal_applications.parquet", "SELECT * FROM formal_applications")
    save("cohort_channels.parquet", """
        SELECT cohort,h,count(*) a,count(grant_age) g,count(pub_age) p,
            count(*) FILTER(WHERE grant_age IS NULL AND pub_age IS NOT NULL) pub_only,
            count(*) FILTER(WHERE grant_age IS NOT NULL AND pub_age IS NULL) grant_only
        FROM formal_applications GROUP BY ALL ORDER BY cohort,h
    """)
    save("diagnostic_panel.parquet", f"""
        WITH matched AS (
            SELECT a.app,a.cohort,min(h.age) age,first(h.frozen ORDER BY h.age) field,a.grant_age IS NOT NULL in_g
            FROM formal_applications a JOIN historical_states h USING(app,cohort)
            WHERE a.h=7 AND h.age<=28 GROUP BY 1,2,5
        ), additions AS (
            SELECT cohort,age,field,'S4_Amatched' layer,count(*) arrivals FROM matched GROUP BY 1,2,3
            UNION ALL SELECT cohort,age,field,'S4_Gmatched',count(*) FROM matched WHERE in_g GROUP BY 1,2,3
        ), grid AS (
            SELECT cohort,age,field,layer,coalesce(arrivals,0) arrivals
            FROM (SELECT DISTINCT cohort,field,layer FROM additions) CROSS JOIN range(29) q(age)
            LEFT JOIN additions USING(cohort,age,field,layer)
        )
        SELECT {keys} FROM diagnostic_h7 WHERE cohort BETWEEN 2005 AND 2018 AND age<=28
        UNION ALL SELECT cohort,age,layer,'frozen',field,arrivals,0,0,
            sum(arrivals) OVER (PARTITION BY cohort,layer,field ORDER BY age)::BIGINT FROM grid
    """)
