# Performance Handler - 1-Minute Interval Implementation

## Changes Made

### ✅ **Old Behavior (Commented Out/Replaced):**
- ❌ Inserted on **every tag change** (~100+ records/minute)
- ❌ No state filtering (inserted during all states)
- ❌ No time intervals
- ❌ High database load

### ✅ **New Behavior (Implemented):**
- ✅ Inserts **every 1 minute** (60 seconds)
- ✅ **State 128 filtering ONLY** (Operating state)
- ✅ Calculates **bottle delta** per minute
- ✅ Tracks **operating_hours_production** (actual seconds in state 128)
- ✅ Inserts **final partial minute record** on state exit
- ✅ Equipment: **Filler, Blow Moulder, Labeller**

---

## Implementation Details

### **1. State Tracking:**
```python
STATE_OPERATING = 128  # Only track when in this state
TRACKING_INTERVAL = 60  # 1 minute in seconds
```

### **2. Data Tracked Per Equipment:**
- `current_state`: Current machine state
- `operating_start`: When state 128 started
- `last_bottle_count`: Bottle count at last measurement
- `current_machine_speed`: Latest machine speed
- `last_tracking_time`: When last record was inserted
- `baseline_bottle_count`: Baseline for delta calculation

### **3. Insert Logic:**

**Every 1 Minute (during state 128):**
- Calculate: `bottle_delta = current_bottles - baseline_bottles`
- Record: `machine_rated_speed` (current speed)
- Record: `operating_hours_production` (60 seconds = 1 minute)
- Update baseline for next interval

**On State Exit (128 → other):**
- Insert **final record** with:
  - Partial minute bottle delta
  - Current speed
  - **Actual seconds** spent in state 128 during that partial minute
  - Example: If state changed after 37 seconds → operating_hours_production = 0.62 minutes

### **4. Columns Populated:**

| Column | Value | Source |
|--------|-------|--------|
| `equipment_id` | 1, 2, 3 | Config (Filler, BM, Labeller) |
| `line_id` | 1 | Config |
| `batch_start` | Previous tracking time | Tracked |
| `batch_end` | Current time | Tracked |
| `machine_rated_speed` | Current speed (Decimal) | Tag |
| `good_units_output` | **Bottle delta** (int) | Calculated |
| `operating_hours_production` | **Actual minutes** (float) | Calculated |
| `planned_production_time` | NULL | Not used |
| All downtime columns | NULL | Not used |
| `created_at` | Auto | DB |
| `updated_at` | Auto | DB |

---

## Tag Monitoring

### **Tags Per Equipment:**

**Filler:**
- State: `MBPCL_KRONES_FL_WS_Cur_State_UDIntValue`
- Bottles: `MBPCL_KRONES_FL_WS_Tot_Bottles`
- Speed: `MBPCL_KRONES_FL_WS_Cur_Mach_Spd`

**Blow Moulder:**
- State: `MBPCL_KRONES_BM_WS_Cur_State_UDIntValue`
- Bottles: `MBPCL_KRONES_BM_WS_Tot_Bottles`
- Speed: `MBPCL_KRONES_BM_WS_Cur_Mach_Spd`

**Labeller:**
- State: `MBPCL_KRONES_LB_WS_Cur_State_UDIntValue`
- Bottles: `MBPCL_KRONES_LB_WS_Tot_Bottles`
- Speed: `MBPCL_KRONES_LB_WS_Cur_Mach_Spd`

---

## Example Scenario

### **Timeline:**

```
10:00:00 - Machine enters state 128 (Operating)
           → Start tracking, set baseline bottles = 1000
           
10:01:00 - 1 minute elapsed
           → Current bottles = 1350
           → Bottle delta = 1350 - 1000 = 350
           → Speed = 350.5 BPM
           → Operating hours = 1.0 minute (60 seconds)
           → INSERT RECORD
           → Update baseline = 1350
           
10:02:00 - 1 minute elapsed
           → Current bottles = 1700
           → Bottle delta = 1700 - 1350 = 350
           → Speed = 350.2 BPM
           → Operating hours = 1.0 minute (60 seconds)
           → INSERT RECORD
           → Update baseline = 1700
           
10:02:37 - Machine exits state 128 (goes to Idle)
           → Current bottles = 1920
           → Bottle delta = 1920 - 1700 = 220
           → Speed = 350.0 BPM
           → Operating hours = 0.62 minutes (37 seconds)
           → INSERT FINAL RECORD
           → Stop tracking
```

**Result:** 3 records inserted for 2 minutes 37 seconds of operation

---

## Frequency Comparison

| Handler | Old | New |
|---------|-----|-----|
| **Inserts/minute** | ~100 per equipment | 1 per equipment |
| **Total inserts/hour** | ~6000 per equipment | 60 per equipment |
| **Database load** | Very high | Low |
| **Data granularity** | Every change | 1-minute intervals |

**Reduction:** ~99% fewer database inserts! 🎉

---

## Files Modified

1. **oee_availability/oee_performance_handler.py** - Completely rewritten
   - Old version backed up as: `oee_performance_handler_old.py.bak`
   - New version implements 1-minute interval logic

---

## Testing Checklist

- [ ] Start machine in state 128 (Operating)
- [ ] Verify record inserted every 1 minute
- [ ] Check bottle_delta calculation (should show bottles produced per minute)
- [ ] Check operating_hours_production = 1.0 for full minutes
- [ ] Exit state 128 mid-minute
- [ ] Verify final partial minute record inserted
- [ ] Check operating_hours_production < 1.0 for partial minute
- [ ] Confirm NO inserts when state ≠ 128
- [ ] Test all 3 equipment (Filler, Blow Moulder, Labeller)
- [ ] Monitor database connection count (should stay ≤20)

---

## Database Query to Verify

```sql
-- Check recent performance records
SELECT 
    equipment_id,
    batch_start,
    batch_end,
    good_units_output as bottle_delta,
    machine_rated_speed,
    operating_hours_production,
    created_at
FROM f_krones_oee_performance
ORDER BY created_at DESC
LIMIT 50;

-- Check insert frequency (should be ~1 per minute per equipment)
SELECT 
    equipment_id,
    DATE_TRUNC('minute', created_at) as minute,
    COUNT(*) as records_per_minute
FROM f_krones_oee_performance
WHERE created_at > NOW() - INTERVAL '1 hour'
GROUP BY equipment_id, DATE_TRUNC('minute', created_at)
ORDER BY minute DESC;
```

---

## Notes

- **Old handler backed up** at: `oee_availability/oee_performance_handler_old.py.bak`
- **Batch writer integration** intact (uses oee_queue)
- **Qt signals** updated to emit: (equipment_code, bottle_delta, speed, operating_seconds, performance_id)
- **Zero syntax errors** verified
- **Matches logic** from performance_operating_hours_handler.py (30-min version)

---

## Ready for Testing! 🚀
