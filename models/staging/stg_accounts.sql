with source as (
    select * from {{ source('fintech_raw', 'raw_accounts') }}
),

cleaned as (
    select
        cast(account_id as string) as account_id,
        cast(customer_id as string) as customer_id,
        upper(trim(account_status)) as account_status,
        trim(iban) as iban,
        upper(trim(currency)) as currency,
        cast(opened_at as timestamp) as opened_at_utc
    from source
    qualify row_number() over (
        partition by account_id
        order by opened_at desc
    ) = 1
)

select * from cleaned