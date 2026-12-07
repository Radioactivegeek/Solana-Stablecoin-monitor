ALTER TABLE pools
    DROP CONSTRAINT IF EXISTS pools_pool_address_key;

CREATE UNIQUE INDEX IF NOT EXISTS pools_stablecoin_address_idx
    ON pools (stablecoin_id, pool_address);
