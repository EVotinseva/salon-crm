from db.queries import get_active_tariffs, get_all_devices, get_category_popularity


#скоринг тарифов по контентной фильтрации

def recommend_tariffs(
    client_id: int,
    budget: float,
    internet_priority: float,
    calls_priority: float,
    operator_id: int | None = None,
    min_internet_gb: int = 0,
    min_minutes: int = 0,
    min_sms: int = 0,
    top_n: int = 3,
) -> list[dict]:
    #none в полях тарифа означает безлимит ноль означает нет пакета вообще
    if budget <= 0:
        return []

    results: list[dict] = []
    for t in get_active_tariffs():
        fee  = float(t["monthly_fee"])
        gb   = t["internet_gb"]
        mins = t["minutes"]
        sms  = t["sms"]

        #жёсткие фильтры
        if fee > budget:
            continue
        #безлимит всегда проходит ноль не проходит если минимум задан
        if min_internet_gb > 0 and (gb   is not None and gb   < min_internet_gb):
            continue
        if min_minutes     > 0 and (mins is not None and mins < min_minutes):
            continue
        if min_sms         > 0 and (sms  is not None and sms  < min_sms):
            continue

        #скоринг
        def _norm(v, cap):
            if v is None: return 1.0
            if v == 0:    return 0.0
            return min(v / cap, 1.0)

        budget_score   = (budget - fee) / budget * 0.28
        internet_score = _norm(gb,   30)  * internet_priority * 0.37
        calls_score    = _norm(mins, 500) * calls_priority    * 0.25
        sms_score      = _norm(sms,  200)                     * 0.10
        score          = budget_score + internet_score + calls_score + sms_score

        if operator_id is not None and t["operator_id"] == operator_id:
            score += 0.10

        results.append({**dict(t), "score": round(score, 4)})

    results.sort(key=lambda x: x["score"], reverse=True)
    return results[:top_n]


#скоринг устройств по бюджету характеристикам и популярности категории

def recommend_devices(
    client_id: int,
    budget: float,
    category_id: int | None = None,
    min_ram: int = 0,
    storage_priority: float = 0.5,
    top_n: int = 3,
) -> list[dict]:
    if budget <= 0:
        return []

    popularity = get_category_popularity()
    max_pop    = max(popularity.values(), default=1) or 1

    results: list[dict] = []
    for d in get_all_devices(in_stock_only=True):
        price = float(d["current_price"])
        if price > budget:
            continue
        if category_id is not None and d["category_id"] != category_id:
            continue

        ram     = d.get("ram_gb")
        storage = d.get("storage_gb")
        pop     = popularity.get(d["category_id"], 0) / max_pop

        #если задан минимальный ram исключаем и устройства с меньшим ram и аксессуары без ram
        if min_ram > 0:
            if ram is None or ram < min_ram:
                continue

        if ram is None:
            #аксессуары и часы считаем по упрощённой формуле только бюджет и популярность
            score = (budget - price) / budget * 0.60 + pop * 0.40
        else:
            ram_score     = min(ram / 12, 1.0) * 0.25
            storage_score = (min(storage / 512, 1.0) if storage else 0.0) * storage_priority * 0.20
            budget_score  = (budget - price) / budget * 0.30
            pop_score     = pop * 0.25
            score         = budget_score + ram_score + storage_score + pop_score

        results.append({**dict(d), "score": round(score, 4)})

    results.sort(key=lambda x: x["score"], reverse=True)
    return results[:top_n]
