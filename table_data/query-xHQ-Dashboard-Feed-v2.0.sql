CREATE TABLE d_country_master (
    country_id BIGSERIAL PRIMARY KEY,
    country_name VARCHAR(64),
    country_code VARCHAR(16),
    description VARCHAR(256),
    created_at TIMESTAMP DEFAULT now(),
    updated_at TIMESTAMP DEFAULT now()
);

CREATE TABLE d_region_master (
    region_id BIGSERIAL PRIMARY KEY,
    region_name VARCHAR(64),
    region_code VARCHAR(16),
    description VARCHAR(256),
    country_id BIGINT,
    created_at TIMESTAMP DEFAULT now(),
    updated_at TIMESTAMP DEFAULT now()
);

CREATE TABLE d_plant_master (
    plant_id BIGSERIAL PRIMARY KEY,
    plant_name VARCHAR(64),
    plant_code VARCHAR(16),
    area VARCHAR(64),
    description VARCHAR(256),
    region_id BIGINT,
    created_at TIMESTAMP DEFAULT now(),
    updated_at TIMESTAMP DEFAULT now()
);

CREATE TABLE d_line_master (
    line_id BIGSERIAL PRIMARY KEY,
    line_name VARCHAR(64),
    line_code VARCHAR(16),
    description VARCHAR(256),
    plant_id BIGINT,
    created_at TIMESTAMP DEFAULT now(),
    updated_at TIMESTAMP DEFAULT now()
);

CREATE TABLE d_equipment_master (
    equipment_id BIGSERIAL PRIMARY KEY,
    equipment_code VARCHAR(16),
    equipment_name VARCHAR(16),
    equipment_type VARCHAR(256),
    category_id BIGINT,
    description VARCHAR(256),
    parent_equipment_id BIGINT,
    line_id BIGINT,
    manufacturer VARCHAR(64),
    model_number VARCHAR(24),
    serial_number VARCHAR(64),
    installation_date TIMESTAMP,
    commissioned_date TIMESTAMP,
    status VARCHAR(16),
    criticality VARCHAR(16),
    power_rating_kw VARCHAR(16),
    ip_address VARCHAR(16),
    vendor_contact VARCHAR(16),
    created_at TIMESTAMP DEFAULT now(),
    updated_at TIMESTAMP DEFAULT now()
);

ALTER TABLE d_equipment_master ADD COLUMN IF NOT EXISTS tag_prefix VARCHAR(32);

CREATE INDEX idx_region_country_id ON d_region_master(country_id);
CREATE INDEX idx_plant_region_id ON d_plant_master(region_id);
CREATE INDEX idx_line_plant_id ON d_line_master(plant_id);
CREATE INDEX idx_equipment_line_id ON d_equipment_master(line_id);

CREATE TABLE f_krones_oee_availability (
    availability_id BIGSERIAL PRIMARY KEY,

    line_id BIGINT NOT NULL,        -- refers to d_line_master.line_id (no FK)
    equipment_id BIGINT NOT NULL,   -- refers to d_equipment_master.equipment_id (no FK)

    batch_start TIMESTAMP NULL,
    batch_end   TIMESTAMP NULL,

    planned_production_time NUMERIC(10,2) NOT NULL,

    not_scheduled NUMERIC(10,2) DEFAULT 0,
    cleaning_in_place NUMERIC(10,2) DEFAULT 0,
    external_cleaning NUMERIC(10,2) DEFAULT 0,
    change_over NUMERIC(10,2) DEFAULT 0,
    line_issue NUMERIC(10,2) DEFAULT 0,
    external_cause NUMERIC(10,2) DEFAULT 0,
    planned_maintenance NUMERIC(10,2) DEFAULT 0,
    randd_trials NUMERIC(10,2) DEFAULT 0,
    others NUMERIC(10,2) DEFAULT 0,

    created_at TIMESTAMP DEFAULT now(),
    updated_at TIMESTAMP DEFAULT now()
);

CREATE VIEW v_krones_equipment_availability AS
SELECT
    fa.availability_id,

    fa.line_id,
    lm.line_name,

    fa.equipment_id,
    em.equipment_name,
    em.equipment_code,

    fa.batch_start,
    fa.batch_end,

    fa.planned_production_time,

    -- Overall Downtime
    (
        fa.not_scheduled
        + fa.cleaning_in_place
        + fa.external_cleaning
        + fa.change_over
        + fa.line_issue
        + fa.external_cause
        + fa.planned_maintenance
        + fa.randd_trials
        + fa.others
    ) AS overall_downtime,

    -- Actual Run Time
    (
        fa.planned_production_time
        -
        (
            fa.not_scheduled
            + fa.cleaning_in_place
            + fa.external_cleaning
            + fa.change_over
            + fa.line_issue
            + fa.external_cause
            + fa.planned_maintenance
            + fa.randd_trials
            + fa.others
        )
    ) AS actual_run_time,

    -- Availability %
    CASE
        WHEN fa.planned_production_time > 0 THEN
            (
                fa.planned_production_time
                -
                (
                    fa.not_scheduled
                    + fa.cleaning_in_place
                    + fa.external_cleaning
                    + fa.change_over
                    + fa.line_issue
                    + fa.external_cause
                    + fa.planned_maintenance
                    + fa.randd_trials
                    + fa.others
                )
            ) / fa.planned_production_time
        ELSE 0
    END AS availability

FROM f_krones_oee_availability fa
LEFT JOIN d_equipment_master em
    ON fa.equipment_id = em.equipment_id
LEFT JOIN d_line_master lm
    ON fa.line_id = lm.line_id;


CREATE OR REPLACE VIEW v_krones_oee_availability AS
SELECT
    availability_id,
    equipment_id,
    line_id,
    batch_start,
    batch_end,

    planned_production_time,

    -- Overall Downtime
    (
        COALESCE(not_scheduled,0)
      + COALESCE(cleaning_in_place,0)
      + COALESCE(external_cleaning,0)
      + COALESCE(change_over,0)
      + COALESCE(line_issue,0)
      + COALESCE(external_cause,0)
      + COALESCE(planned_maintenance,0)
      + COALESCE(randd_trials,0)
      + COALESCE(others,0)
    ) AS overall_downtime,

    -- Actual Run Time
    (planned_production_time -
        (
            COALESCE(not_scheduled,0)
          + COALESCE(cleaning_in_place,0)
          + COALESCE(external_cleaning,0)
          + COALESCE(change_over,0)
          + COALESCE(line_issue,0)
          + COALESCE(external_cause,0)
          + COALESCE(planned_maintenance,0)
          + COALESCE(randd_trials,0)
          + COALESCE(others,0)
        )
    ) AS actual_run_time,

    -- Availability %
    CASE
        WHEN planned_production_time > 0
        THEN
            (
                (planned_production_time -
                    (
                        COALESCE(not_scheduled,0)
                      + COALESCE(cleaning_in_place,0)
                      + COALESCE(external_cleaning,0)
                      + COALESCE(change_over,0)
                      + COALESCE(line_issue,0)
                      + COALESCE(external_cause,0)
                      + COALESCE(planned_maintenance,0)
                      + COALESCE(randd_trials,0)
                      + COALESCE(others,0)
                    )
                )
                / planned_production_time
            ) * 100
        ELSE 0
    END AS availability_percentage,

    created_at,
    updated_at
FROM f_krones_oee_availability;


CREATE TABLE f_krones_oee_performance (
    performance_id BIGSERIAL PRIMARY KEY,

    equipment_id BIGINT,
    line_id BIGINT,

    batch_start TIMESTAMP NULL,
    batch_end TIMESTAMP NULL,

    planned_production_time NUMERIC(10,2),   -- minutes
    machine_rated_speed NUMERIC(10,2),        -- bottles per minute
    good_units_output BIGINT,                 -- good bottles produced

    -- Downtime buckets (minutes)
    not_scheduled NUMERIC(10,2),
    cleaning_in_place NUMERIC(10,2),
    external_cleaning NUMERIC(10,2),
    change_over NUMERIC(10,2),
    line_issue NUMERIC(10,2),
    external_cause NUMERIC(10,2),
    planned_maintenance NUMERIC(10,2),
    randd_trials NUMERIC(10,2),
    others NUMERIC(10,2),

    created_at TIMESTAMP DEFAULT now(),
    updated_at TIMESTAMP DEFAULT now()
);


CREATE OR REPLACE VIEW v_krones_oee_performance AS
SELECT
    performance_id,
    equipment_id,
    line_id,
    batch_start,
    batch_end,

    planned_production_time,
    machine_rated_speed,
    good_units_output,

    -- Overall Downtime
    (
        COALESCE(not_scheduled,0)
      + COALESCE(cleaning_in_place,0)
      + COALESCE(external_cleaning,0)
      + COALESCE(change_over,0)
      + COALESCE(line_issue,0)
      + COALESCE(external_cause,0)
      + COALESCE(planned_maintenance,0)
      + COALESCE(randd_trials,0)
      + COALESCE(others,0)
    ) AS overall_downtime,

    -- Actual Run Time
    (planned_production_time -
        (
            COALESCE(not_scheduled,0)
          + COALESCE(cleaning_in_place,0)
          + COALESCE(external_cleaning,0)
          + COALESCE(change_over,0)
          + COALESCE(line_issue,0)
          + COALESCE(external_cause,0)
          + COALESCE(planned_maintenance,0)
          + COALESCE(randd_trials,0)
          + COALESCE(others,0)
        )
    ) AS actual_run_time,

    -- Performance %
    CASE
        WHEN machine_rated_speed > 0
         AND (planned_production_time -
                (
                    COALESCE(not_scheduled,0)
                  + COALESCE(cleaning_in_place,0)
                  + COALESCE(external_cleaning,0)
                  + COALESCE(change_over,0)
                  + COALESCE(line_issue,0)
                  + COALESCE(external_cause,0)
                  + COALESCE(planned_maintenance,0)
                  + COALESCE(randd_trials,0)
                  + COALESCE(others,0)
                )
             ) > 0
        THEN
            (
                good_units_output::NUMERIC
                / (
                    machine_rated_speed *
                    (planned_production_time -
                        (
                            COALESCE(not_scheduled,0)
                          + COALESCE(cleaning_in_place,0)
                          + COALESCE(external_cleaning,0)
                          + COALESCE(change_over,0)
                          + COALESCE(line_issue,0)
                          + COALESCE(external_cause,0)
                          + COALESCE(planned_maintenance,0)
                          + COALESCE(randd_trials,0)
                          + COALESCE(others,0)
                        )
                    )
                )
            ) * 100
        ELSE 0
    END AS performance_percentage,

    created_at,
    updated_at
FROM f_krones_oee_performance;

CREATE TABLE f_krones_oee_quality (
    quality_id BIGSERIAL PRIMARY KEY,

    equipment_id BIGINT,
    line_id BIGINT,

    batch_start TIMESTAMP NULL,
    batch_end TIMESTAMP NULL,

    good_units_output BIGINT,          -- accepted bottles
    total_units_processed BIGINT,      -- total bottles input/processed

    created_at TIMESTAMP DEFAULT now(),
    updated_at TIMESTAMP DEFAULT now()
);

CREATE OR REPLACE VIEW v_krones_oee_quality AS
SELECT
    quality_id,
    equipment_id,
    line_id,
    batch_start,
    batch_end,

    good_units_output,
    total_units_processed,

    CASE
        WHEN total_units_processed > 0
        THEN
            (good_units_output::NUMERIC / total_units_processed) * 100
        ELSE 0
    END AS quality_percentage,

    (total_units_processed - good_units_output) AS rejected_units,

    created_at,
    updated_at
FROM f_krones_oee_quality;


CREATE OR REPLACE VIEW v_krones_oee_equipment AS
SELECT
    a.equipment_id,
    e.equipment_name,            
    a.line_id,
    l.line_name,                 
    a.batch_start,
    a.batch_end,
    a.availability_percentage,
    p.performance_percentage,
    q.quality_percentage,

    (
        a.availability_percentage
      * p.performance_percentage
      * q.quality_percentage
    ) / 10000 AS oee_percentage

FROM v_krones_oee_availability a

JOIN v_krones_oee_performance p
  ON a.equipment_id = p.equipment_id
 AND a.batch_start = p.batch_start
 AND a.batch_end   = p.batch_end

JOIN v_krones_oee_quality q
  ON a.equipment_id = q.equipment_id
 AND a.batch_start = q.batch_start
 AND a.batch_end   = q.batch_end

LEFT JOIN d_line_master l
  ON a.line_id = l.line_id

LEFT JOIN d_equipment_master e
  ON a.equipment_id = e.equipment_id;


CREATE OR REPLACE VIEW v_krones_oee_line AS
SELECT
    e.line_id,
    l.line_name,                 
    e.batch_start,
    e.batch_end,

    -- Weighted Availability
    SUM(a.actual_run_time * a.availability_percentage)
    / NULLIF(SUM(a.actual_run_time),0) AS availability_percentage,

    -- Weighted Performance
    SUM(p.actual_run_time * p.performance_percentage)
    / NULLIF(SUM(p.actual_run_time),0) AS performance_percentage,

    -- Weighted Quality
    SUM(q.good_units_output)::NUMERIC
    / NULLIF(SUM(q.total_units_processed),0) * 100 AS quality_percentage,

    -- Final Line OEE
    (
        (
            SUM(a.actual_run_time * a.availability_percentage)
            / NULLIF(SUM(a.actual_run_time),0)
        )
        *
        (
            SUM(p.actual_run_time * p.performance_percentage)
            / NULLIF(SUM(p.actual_run_time),0)
        )
        *
        (
            SUM(q.good_units_output)::NUMERIC
            / NULLIF(SUM(q.total_units_processed),0) * 100
        )
    ) / 10000 AS oee_percentage

FROM v_krones_oee_equipment e

JOIN v_krones_oee_availability a
  ON e.equipment_id = a.equipment_id
 AND e.batch_start = a.batch_start
 AND e.batch_end   = a.batch_end

JOIN v_krones_oee_performance p
  ON e.equipment_id = p.equipment_id
 AND e.batch_start = p.batch_start
 AND e.batch_end   = p.batch_end

JOIN v_krones_oee_quality q
  ON e.equipment_id = q.equipment_id
 AND e.batch_start = q.batch_start
 AND e.batch_end   = q.batch_end

LEFT JOIN d_line_master l
  ON e.line_id = l.line_id

GROUP BY
    e.line_id,
    l.line_name,
    e.batch_start,
    e.batch_end;


CREATE TABLE wincc_ingest_log (
    equipment_id BIGINT,                 -- logical reference to equipment
    message_id BIGINT,
    event_timestamp TIMESTAMP NOT NULL DEFAULT now()
);

CREATE INDEX idx_wincc_ingest_ts
ON wincc_ingest_log
USING BRIN (event_timestamp);

CREATE INDEX idx_wincc_ingest_eq_ts
ON wincc_ingest_log (equipment_id, event_timestamp);

CREATE INDEX idx_wincc_ingest_msg
ON wincc_ingest_log (message_id);


CREATE TABLE d_wincc_message_metadata (
    equipment_id BIGINT,
    message_id BIGINT,
    message_class VARCHAR(24),
    english TEXT,
    qualification VARCHAR(64)
);


CREATE INDEX idx_wincc_meta_eq_msg
ON d_wincc_message_metadata (equipment_id, message_id);



INSERT INTO d_country_master (
    country_name,
    country_code,
    description
)
VALUES (
    'India',
    'IN',
    'Republic of India'
);

INSERT INTO d_region_master (
    region_name,
    region_code,
    description,
    country_id
)
SELECT
    'Mysore',
    'MYS',
    'Mysore region, Karnataka',
    country_id
FROM d_country_master
WHERE country_name = 'India';

INSERT INTO d_plant_master (
    plant_name,
    plant_code,
    area,
    description,
    region_id
)
SELECT
    'MBCPL',
    'MBCPL',
    'Kellamballi, Karnataka 571313',
    'Muthiah Beverage and Confectionery Pvt Ltd',
    region_id
FROM d_region_master
WHERE region_name = 'Mysore';

INSERT INTO d_line_master (
    line_name,
    line_code,
    description,
    plant_id
)
SELECT
    'KRONES',
    'KRONES',
    'Customer: Reliance Consumer Products Ltd, Commission number: K5973QK, Line Number: C372895, Line Desc: 36,000 BPH HF line @ 600ml',
    plant_id
FROM d_plant_master
WHERE plant_name = 'MBCPL';


INSERT INTO d_equipment_master (
    equipment_code,
    equipment_name,
    line_id
)
SELECT 'FILLER', 'Filler', line_id
FROM d_line_master
WHERE line_name = 'KRONES';

INSERT INTO d_equipment_master (
    equipment_code,
    equipment_name,
    line_id
)
SELECT 'BLOW_MOULDER', 'Blow-Moulder', line_id
FROM d_line_master
WHERE line_name = 'KRONES';

INSERT INTO d_equipment_master (
    equipment_code,
    equipment_name,
    line_id
)
SELECT 'LABELLER', 'Labeller', line_id
FROM d_line_master
WHERE line_name = 'KRONES';

INSERT INTO d_equipment_master (
    equipment_code,
    equipment_name,
    line_id
)
SELECT 'VARIOFLASH_H', 'VarioFlash-H', line_id
FROM d_line_master
WHERE line_name = 'KRONES';

INSERT INTO d_equipment_master (
    equipment_code,
    equipment_name,
    line_id
)
SELECT 'PALLETIZER', 'Palletizer', line_id
FROM d_line_master
WHERE line_name = 'KRONES';

INSERT INTO d_equipment_master (
    equipment_code,
    equipment_name,
    line_id
)
SELECT 'PACK_CONVEYOR', 'Pack-Conveyor', line_id
FROM d_line_master
WHERE line_name = 'KRONES';

INSERT INTO d_equipment_master (
    equipment_code,
    equipment_name,
    line_id
)
SELECT 'NR_PACKER', 'NonReturn-Packer', line_id
FROM d_line_master
WHERE line_name = 'KRONES';


CREATE TABLE f_krones_mechanical_efficiency (
    id BIGSERIAL PRIMARY KEY,

    line_id BIGINT,
    equipment_id BIGINT,

    batch_start TIMESTAMP NULL,
    batch_end TIMESTAMP NULL,

    planned_production_time NUMERIC(10,2),   -- minutes
    idle_time NUMERIC(10,2),                  -- minutes
    actual_run_time NUMERIC(10,2),            -- minutes (stored for traceability)

    line_speed NUMERIC(10,2),                 -- bottles per minute
    earned_time NUMERIC(12,2),                -- bottles (runtime × speed)

    total_good_units_bottles NUMERIC(12,2),   -- count

    created_at TIMESTAMP DEFAULT now()
);

CREATE OR REPLACE VIEW v_krones_mechanical_efficiency AS
SELECT
    f.line_id,
    l.line_name,

    f.equipment_id,
    e.equipment_name,

    f.batch_start,
    f.batch_end,

    f.total_good_units_bottles,
    f.earned_time,

    CASE
        WHEN f.earned_time > 0
        THEN ROUND((f.total_good_units_bottles / f.earned_time) * 100, 2)
        ELSE 0
    END AS mechanical_efficiency_percentage

FROM f_krones_mechanical_efficiency f
LEFT JOIN d_line_master l ON f.line_id = l.line_id
LEFT JOIN d_equipment_master e ON f.equipment_id = e.equipment_id;

CREATE TABLE f_krones_process_efficiency (
    id BIGSERIAL PRIMARY KEY,

    line_id BIGINT,
    equipment_id BIGINT,

    batch_start TIMESTAMP NULL,
    batch_end TIMESTAMP NULL,

    planned_production_time NUMERIC(10,2),   -- minutes
    idle_time NUMERIC(10,2),                  -- minutes
    actual_run_time NUMERIC(10,2),            -- minutes

    line_speed NUMERIC(10,2),                 -- bottles per minute
    earned_time NUMERIC(12,2),                -- bottles

    cip_time NUMERIC(10,2),                   -- minutes (manual input)

    total_units_produced_bottles NUMERIC(12,2),

    created_at TIMESTAMP DEFAULT now()
);

CREATE OR REPLACE VIEW v_krones_process_efficiency AS
SELECT
    f.line_id,
    l.line_name,

    f.equipment_id,
    e.equipment_name,

    f.batch_start,
    f.batch_end,

    f.total_units_produced_bottles,
    f.earned_time,
    f.cip_time,

    CASE
        WHEN (f.earned_time + (f.cip_time * f.line_speed / 60)) > 0
        THEN ROUND(
            (f.total_units_produced_bottles /
            (f.earned_time + (f.cip_time * f.line_speed / 60))) * 100, 2
        )
        ELSE 0
    END AS process_efficiency_percentage

FROM f_krones_process_efficiency f
LEFT JOIN d_line_master l ON f.line_id = l.line_id
LEFT JOIN d_equipment_master e ON f.equipment_id = e.equipment_id;



