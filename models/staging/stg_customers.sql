with source as (
    select * from {{ source('fintech_raw', 'raw_customers') }}
),

cleaned as (
    select
        cast(customer_id as string) as customer_id,
        trim(full_name) as full_name,
        lower(trim(email)) as email,
        upper(trim(country_code)) as country_code,
        upper(trim(kyc_status)) as kyc_status,
        upper(trim(risk_tier)) as risk_tier,
        cast(credit_limit_eur as decimal(15, 2)) as credit_limit_eur,
        cast(created_at as timestamp) as created_at_utc,
        cast(updated_at as timestamp) as updated_at_utc
    from source
    where customer_id is not null
    qualify row_number() over (
        partition by customer_id
        order by updated_at desc
    ) = 1
)

select * from cleaned