/* Preview 12. Allocation policy is enabled only for verified, unobserved
 * typed units with the current ABI. The guest's explicit step always wins. */
__attribute__((used)) static const char policy_abi[]="KFC2912_ALLOCATION_V1";
enum { BUDGET_CEILING=2048, TINY_CELLS=40 };
static struct allocation_policy {
    bool enabled;
    unsigned cheap, raises, cuts, extensions, batches, floor, cooldown, dense;
} policy;

static void policy_reset(bool enabled) {
    policy=(struct allocation_policy){.enabled=enabled};
    REGION.object_budget=enabled ? KFC_DEFAULT_STEP : 0;
}

/* Only resize the part of this nursery which already belongs to us.
 * A request includes every header in the batch. Preserve a walkable
 * suffix in an interior run, never moving an old object or collecting. */
static bool extend_region(struct kfc_arena *a,uint64_t cells,bool batch) {
    if (!policy.enabled || REGION.sealed || !a->young || !cells || cells>KFC_NURSERY_MAX ||
        !kfc_young(a->m) || REGION.top<REGION.base || REGION.top>REGION.limit ||
        REGION.limit-REGION.base>KFC_NURSERY_MAX || sample.hold) return false;
    unsigned end=REGION.reserved_end ? REGION.reserved_end-KFC_HEADER_CELLS : kfc_limit(a->m)-1;
    if (end<REGION.top || cells>end-REGION.top) return false;
    unsigned wanted=(unsigned)(REGION.top-REGION.base+cells);
    if (wanted>KFC_NURSERY_MAX) return false;
    unsigned limit=gen.target;
    if (!limit || limit>KFC_NURSERY_MAX) return false;
    while (limit<wanted) limit*=2;
    if (limit>KFC_NURSERY_MAX) limit=KFC_NURSERY_MAX;
    if (gen.survival>60 && cells<gen.target/8 && !batch) return false;
    if (limit>gen.target) adjust_target(limit);
    if (limit>end-REGION.base) limit=(unsigned)(end-REGION.base);
    REGION.limit=REGION.base+limit;
    ++policy.extensions;
    policy.batches+=batch;
    /* Keep the new size for the next short burst instead of oscillating
     * near a size-class boundary, e.g. array payload plus six header cells. */
    policy.floor=gen.target;
    policy.cooldown=2;
    return true;
}

/* A high rate of *objects* can hit 512 well before the byte target.
 * Require two cheap, low-survival collections to amortize more objects;
 * reduce at once after costly promotion or an over-budget pause. */
static void policy_after_minor(const kfc_cell *m,unsigned cells,unsigned blocks) {
    if (!policy.enabled || m[KFC_STEP]) return;
    unsigned budget=REGION.object_budget;
    /* A burst of small records may be almost entirely reachable while the
     * producer is still constructing its graph. Avoid promoting every 512
     * objects when collection time and physical capacity both permit it. */
    if (gen.wide && blocks>=budget*3/4 && cells<=blocks*16u &&
            (gen.survival>=75 || budget>BUDGET_CEILING) && !sample.hold &&
            sample.pause && sample.pause<PAUSE_GOAL_NS/2) {
        unsigned next=budget;
        if (next<GEN_WORK) next*=2;
        unsigned estimate=(unsigned)(((uint64_t)cells*next+blocks-1)/blocks);
        unsigned goal=gen.target;
        while (goal<estimate && goal<KFC_NURSERY_MAX) goal*=2;
        if (goal>=estimate && goal<=KFC_NURSERY_MAX &&
                kfc_limit(m)>REGION.top && kfc_limit(m)-REGION.top>estimate) {
            if (goal>gen.target) adjust_target(goal);
            if (budget!=next) ++policy.raises;
            REGION.object_budget=next;
            return;
        }
    }
    if (sample.pause>PAUSE_GOAL_NS || sample.hold || gen.survival>=30 ||
        (blocks && cells>blocks*64u)) {
        policy.cheap=policy.cooldown=0;
        if (budget>KFC_DEFAULT_STEP) {
            REGION.object_budget=budget/2;
            ++policy.cuts;
        }
        return;
    }
    if (policy.cooldown) {
        if (gen.target<policy.floor) adjust_target(policy.floor);
        --policy.cooldown;
    }
    if (!blocks || blocks<budget*3/4 || cells>blocks*TINY_CELLS ||
        gen.survival>22 || !sample.pause || sample.pause>PAUSE_GOAL_NS/2) {
        policy.cheap=0;
        return;
    }
    if (++policy.cheap<2) return;
    policy.cheap=0;
    if (budget>=BUDGET_CEILING) return;
    unsigned next=budget*2;
    unsigned prediction=(unsigned)(((uint64_t)cells*next+blocks-1)/blocks);
    unsigned goal=gen.target;
    while (goal<prediction && goal<KFC_NURSERY_MAX) goal*=2;
    if (goal<prediction || goal>KFC_NURSERY_MAX) return;
    if (goal>gen.target) adjust_target(goal);
    REGION.object_budget=next;
    ++policy.raises;
}
