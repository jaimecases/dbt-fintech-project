with source as (
    select * from {{ source('fintech_raw', 'raw_exchange_rates') }}
),

cleaned as (
    select
        cast(rate_date as date) as rate_date,
        upper(trim(currency)) as base_currency,
        cast(rate_to_eur as decimal(10, 4)) as exchange_rate
    from source
)

select * from cleaned