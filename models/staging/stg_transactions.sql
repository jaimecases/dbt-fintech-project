with source as (
    select * from {{ source('fintech_raw', 'raw_transactions') }}
),

renamed as (
    select
        cast(transaction_id as string) as transaction_id,
        cast(account_id as string) as account_id,
        cast(merchant_id as string) as merchant_id,
        cast(mcc_code as int) as mcc_code,
        cast(amount as decimal(15, 2)) as amount,
        upper(trim(currency)) as currency,
        upper(trim(transaction_type)) as transaction_type,
        upper(trim(status)) as status,
        cast(created_at as timestamp) as created_at_utc,
        cast(updated_at as timestamp) as updated_at_utc
    from source
    where transaction_id is not null
    qualify row_number() over (
        partition by transaction_id
        order by updated_at desc, created_at desc
    ) = 1
)

select * from renamed