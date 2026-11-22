import frappe
from erpnext.assets.doctype.asset_depreciation_schedule.asset_depreciation_schedule import (
    AssetDepreciationSchedule,
)
from frappe.utils import (
    add_days,
    add_months,
    cint,
    date_diff,
    flt,
    get_last_day,
    getdate,
    is_last_day_of_the_month,
    month_diff,
)

from nepal_compliance.nepali_date_utils.bs_periods import (
    advance,
    end_of,
    is_fiscal_period_month,
    next_fiscal_period_end,
)
from nepal_compliance.nepali_date_utils.nepali_date import ad_to_bs


def get_total_days(date, frequency):
    """Days in the depreciation period that ends on date (ERPNext's own rule)."""
    period_start_date = add_months(date, cint(frequency) * -1)
    if is_last_day_of_the_month(date):
        period_start_date = get_last_day(period_start_date)
    return date_diff(date, period_start_date)


def _get_pro_rata_amt(row, depreciation_amount, from_date, to_date):
    """Share of one period's depreciation for from_date..to_date, as (amount, days, months).

    ERPNext 16 moved this onto the schedule controller, where it reads the
    amount and finance book row from the document being built. The BS
    recalculation works on rows after ERPNext is done, so it keeps this
    stateless form with the same arithmetic.
    """
    days = date_diff(to_date, from_date) + 1
    months = month_diff(to_date, from_date)
    total_days = get_total_days(to_date, row.frequency_of_depreciation)
    return (depreciation_amount * flt(days)) / flt(total_days), days, months


def bs_aligned_depreciation_start(available_for_use_date, depreciation_start_date, frequency):
    """Next BS fiscal period end on or after the later of use-date and start-date."""
    afu = getdate(available_for_use_date)
    anchor = getdate(depreciation_start_date or available_for_use_date)
    if anchor < afu:
        anchor = afu

    freq = max(cint(frequency), 1)
    bs = ad_to_bs(anchor)
    y, m = next_fiscal_period_end(bs["year"], bs["month"], freq)
    return end_of(y, m)


def is_bs_fiscal_period_end(ad_date, frequency):
    """True when ad_date is the last day of a Nepali fiscal period for frequency."""
    freq = max(cint(frequency), 1)
    d = getdate(ad_date)
    bs = ad_to_bs(d)
    y, m = bs["year"], bs["month"]
    if not is_fiscal_period_month(y, m, freq):
        return False
    return d == end_of(y, m)


def resolve_bs_snap_anchor(posted, pending, available_for_use_date, frequency, opening_booked=0):
    """Return (anchor_ad_date, skip_months) for snapping pending schedule rows.

    Posted JE rows continue from the last posted date. Advance by a full
    frequency only when that date is already a BS fiscal period end; otherwise
    round up to the next period end so a mid-period posted date (e.g. Shrawan
    with quarterly freq) still lands on Ashwin, not Poush.

    Migrated assets with opening_number_of_booked_depreciations but no
    journal_entry yet must skip those opening periods instead of re-anchoring
    at available_for_use_date.
    """
    freq = max(cint(frequency), 1)
    opening = cint(opening_booked)

    if posted:
        last = posted[-1].schedule_date
        # Already on a period end → next period; else keep month and round up
        skip = freq if is_bs_fiscal_period_end(last, freq) else 0
        return last, skip
    if opening and available_for_use_date:
        return available_for_use_date, opening * freq
    if available_for_use_date:
        return available_for_use_date, 0
    return pending[0].schedule_date, 0


def bs_has_pro_rata(available_for_use_date, frequency):
    """True when available_for_use is not the first day of a BS fiscal period."""
    day_before = add_days(getdate(available_for_use_date), -1)
    return not is_bs_fiscal_period_end(day_before, frequency)


def life_end_date(available_for_use_date, total_number_of_depreciations, frequency):
    """Available-for-use anniversary after useful life, matching ERPNext's last stub."""
    afu = getdate(available_for_use_date)
    end = add_months(afu, cint(total_number_of_depreciations) * max(cint(frequency), 1))
    if is_last_day_of_the_month(afu):
        end = get_last_day(end)
    return getdate(end)


def is_end_of_life_pro_rata_stub(
    schedule_date, available_for_use_date, total_number_of_depreciations, frequency
):
    """True when schedule_date is ERPNext's extra last row (AFU + useful life)."""
    if not schedule_date or not available_for_use_date:
        return False
    if cint(total_number_of_depreciations) <= 0:
        return False
    return getdate(schedule_date) == life_end_date(
        available_for_use_date, total_number_of_depreciations, frequency
    )


def _finance_book_total_depreciations(schedule_doc, asset_doc=None):
    """total_number_of_depreciations from the schedule, else the asset finance book."""
    total = cint(schedule_doc.get("total_number_of_depreciations"))
    if total:
        return total
    if not asset_doc:
        return 0
    books = asset_doc.get("finance_books") or []
    if books:
        return cint(books[0].get("total_number_of_depreciations"))
    return cint(asset_doc.get("total_number_of_depreciations"))


class CustomAssetDepreciationSchedule(AssetDepreciationSchedule):
    """Snap ERPNext depreciation rows onto BS fiscal period ends and fix amounts.

    ERPNext 16 builds the schedule in create_depreciation_schedule. Before it
    creates rows, depreciation_start_date is forced to the next Nepali fiscal
    period end after available_for_use (for the chosen frequency). That stops a
    stale yearly Ashadh start from skipping earlier half-year / quarter ends.
    After generation we still snap pending dates onto consecutive BS period
    ends and recompute Straight Line / Manual amounts.
    """

    def get_finance_book_row(self, fb_row=None):
        """Resolve the finance book row, then move its start to a BS period end.

        ERPNext calls this from create_depreciation_schedule after loading the
        asset and before building any row, which is where the start date has
        to be corrected.
        """
        super().get_finance_book_row(fb_row)
        self.align_depreciation_start_to_bs_period_end(self.get_asset_doc(), self.fb_row)

    def create_depreciation_schedule(self, fb_row=None, disposal_date=None):
        """Build the ERPNext schedule, then snap pending dates and amounts to BS periods."""
        super().create_depreciation_schedule(fb_row, disposal_date)

        asset_doc, row = self.get_asset_doc(), self.fb_row
        if not asset_doc or not asset_doc.available_for_use_date:
            return

        self.add_missing_bs_pro_rata_stub(asset_doc, row, date_of_disposal=disposal_date)
        self.snap_schedule_dates_to_bs_month_end(asset_doc, date_of_disposal=disposal_date)
        self.recalculate_amounts_after_bs_snap(asset_doc, row, date_of_disposal=disposal_date)
        # A schedule built for a disposal date is an estimate or a final
        # truncation; neither may move the finance book's start date.
        self.sync_finance_book_start_to_first_pending(
            row, update_asset_finance_book_row=not disposal_date
        )

    def get_asset_doc(self):
        """Asset loaded by ERPNext while building the schedule, if any."""
        return getattr(self, "asset_doc", None)

    def align_depreciation_start_to_bs_period_end(self, asset_doc, row):
        """Set finance-book start to the next BS period end after available-for-use.

        Ignores a stale depreciation_start_date when nothing is booked yet, so
        changing frequency (e.g. yearly → half-yearly) re-anchors correctly.
        With opening booked depreciations, the existing start is only rounded
        forward to a BS period end.
        """
        if not asset_doc or not row or not asset_doc.available_for_use_date:
            return

        freq = row.get("frequency_of_depreciation")
        opening = cint(self.get("opening_number_of_booked_depreciations")) or cint(
            asset_doc.get("opening_number_of_booked_depreciations")
        )

        if opening:
            anchor_start = row.get("depreciation_start_date") or asset_doc.available_for_use_date
        else:
            # Fresh schedule: always first period end on/after put-to-use
            anchor_start = asset_doc.available_for_use_date

        aligned = bs_aligned_depreciation_start(
            asset_doc.available_for_use_date,
            anchor_start,
            freq,
        )
        if getdate(row.depreciation_start_date) != aligned:
            row.depreciation_start_date = aligned

    def add_missing_bs_pro_rata_stub(self, asset_doc, row, date_of_disposal=None):
        """Append the end-of-life stub row when ERPNext's pro-rata check missed it.

        ERPNext rounds depreciation_start_date to the AD month end before
        comparing it with available_for_use, so Ashadh end (e.g. 16 July) is
        read as 31 July. An asset put to use in roughly the first half of a BS
        period then looks like it has a full first period, and the final row up
        to the available-for-use anniversary is never created. The amount is
        filled in later by recalculate_amounts_after_bs_snap.
        """
        if date_of_disposal or not asset_doc or not self._recalculates_bs_amounts(row):
            return

        rows = self.get("depreciation_schedule") or []
        if not rows or rows[-1].get("journal_entry"):
            return

        available = asset_doc.available_for_use_date
        freq = cint(row.get("frequency_of_depreciation")) or 1
        total = _finance_book_total_depreciations(self, asset_doc)
        opening = cint(self.get("opening_number_of_booked_depreciations")) or cint(
            asset_doc.get("opening_number_of_booked_depreciations")
        )
        if not total or len(rows) + opening != total:
            return
        if not bs_has_pro_rata(available, freq):
            return

        self.append_pending_schedule_row(life_end_date(available, total, freq))

    def append_pending_schedule_row(self, schedule_date):
        """Add an unposted row; its amount is set by recalculate_amounts_after_bs_snap."""
        self.append(
            "depreciation_schedule",
            {"schedule_date": schedule_date, "depreciation_amount": 0},
        )

    def snap_schedule_dates_to_bs_month_end(self, asset_doc=None, date_of_disposal=None):
        """Move pending rows onto consecutive BS fiscal period ends.

        Posted rows (with a journal entry) keep their historical dates. The first
        pending date is the next BS fiscal period end after the last posted date
        (without skipping a period when the posted date was mid-period). With no
        posted rows, the series starts at the next fiscal period end on or after
        available_for_use, unless opening booked depreciations require skipping
        those periods first. Later rows advance by frequency_of_depreciation months.
        The extra ERPNext end-of-life stub (available-for-use + useful life) is
        left on that anniversary instead of being moved to a period end.
        Rows never move past date_of_disposal: ERPNext places the terminal row at
        the disposal date, and snapping must not push it beyond it.
        """
        rows = self.get("depreciation_schedule") or []
        if not rows:
            return

        posted = [r for r in rows if r.get("journal_entry")]
        pending = [r for r in rows if not r.get("journal_entry")]
        if not pending:
            return

        freq = cint(self.get("frequency_of_depreciation")) or 1
        opening = cint(self.get("opening_number_of_booked_depreciations")) or cint(
            (asset_doc or {}).get("opening_number_of_booked_depreciations")
        )
        available = asset_doc.get("available_for_use_date") if asset_doc else None
        total_depreciations = _finance_book_total_depreciations(self, asset_doc)

        anchor, skip = resolve_bs_snap_anchor(
            posted, pending, available, freq, opening_booked=opening
        )

        bs = ad_to_bs(getdate(anchor))
        y, m = advance(bs["year"], bs["month"], skip)
        y, m = next_fiscal_period_end(y, m, freq)

        for idx, schedule_row in enumerate(pending):
            is_last = idx == len(pending) - 1
            if (
                is_last
                and not date_of_disposal
                and is_end_of_life_pro_rata_stub(
                    schedule_row.schedule_date,
                    available,
                    total_depreciations,
                    freq,
                )
            ):
                continue
            schedule_row.schedule_date = end_of(y, m)
            y, m = advance(y, m, freq)

        self._cap_pending_rows_at_disposal(pending, date_of_disposal)

    def _cap_pending_rows_at_disposal(self, pending, date_of_disposal):
        """Keep one terminal row on date_of_disposal; drop later pending rows."""
        if not date_of_disposal:
            return

        disposal = getdate(date_of_disposal)
        rows = self.get("depreciation_schedule") or []
        drop = []
        reached_disposal = False
        for schedule_row in pending:
            if reached_disposal:
                drop.append(schedule_row)
                continue
            if getdate(schedule_row.schedule_date) >= disposal:
                schedule_row.schedule_date = disposal
                reached_disposal = True
        for schedule_row in drop:
            rows.remove(schedule_row)

    def recalculate_amounts_after_bs_snap(self, asset_doc, row, date_of_disposal=None):
        """Rebuild SL/Manual amounts from BS-snapped dates.

        First pending row is pro-rated from the period start through its snapped
        schedule_date (capped at one full period); middle rows use the full
        period amount; the last pending row takes the residual so accumulated
        depreciation hits salvage, except on early disposal where that row is
        pro-rated to date_of_disposal instead of absorbing remaining life.
        Rows that end up with no amount are dropped.
        """
        if not asset_doc or not self._recalculates_bs_amounts(row):
            return

        rows = self.get("depreciation_schedule") or []
        pending = [r for r in rows if not r.get("journal_entry")]
        if not pending:
            return

        precision = asset_doc.precision("net_purchase_amount")
        full_amt = (
            flt(asset_doc.net_purchase_amount) - flt(row.expected_value_after_useful_life)
        ) / flt(row.total_number_of_depreciations)

        freq = cint(row.get("frequency_of_depreciation")) or cint(
            self.get("frequency_of_depreciation")
        ) or 1
        opening = cint(self.get("opening_number_of_booked_depreciations")) or cint(
            asset_doc.get("opening_number_of_booked_depreciations")
        )

        posted = [r for r in rows if r.get("journal_entry")]
        if posted:
            accum = flt(posted[-1].accumulated_depreciation_amount)
            period_from = add_days(getdate(posted[-1].schedule_date), 1)
        elif opening:
            # First pending period begins the day after the last opening period end
            accum = flt(self.opening_accumulated_depreciation)
            first_bs = ad_to_bs(getdate(pending[0].schedule_date))
            prev_y, prev_m = advance(first_bs["year"], first_bs["month"], -freq)
            period_from = add_days(end_of(prev_y, prev_m), 1)
        else:
            accum = flt(self.opening_accumulated_depreciation)
            period_from = getdate(asset_doc.available_for_use_date)

        target_total = flt(asset_doc.net_purchase_amount) - flt(
            row.expected_value_after_useful_life
        )
        total_depreciations = cint(row.total_number_of_depreciations)
        booked = len(posted) + opening

        for idx, schedule_row in enumerate(pending):
            is_last = idx == len(pending) - 1
            is_end_of_life = (booked + idx + 1) >= total_depreciations
            is_early_disposal = (
                bool(date_of_disposal)
                and is_last
                and not is_end_of_life
                and getdate(schedule_row.schedule_date) == getdate(date_of_disposal)
            )
            if is_early_disposal:
                # ERPNext booked this row as pro-rata to disposal. Do not replace
                # it with the remaining useful-life residual.
                from_date = (
                    period_from
                    if idx == 0
                    else add_days(getdate(pending[idx - 1].schedule_date), 1)
                )
                amount, _days, _months = _get_pro_rata_amt(
                    row, full_amt, from_date, schedule_row.schedule_date
                )
                amount = flt(min(amount, full_amt), precision)
            elif is_last:
                # Last pending row takes the residual so accumulated
                # depreciation lands exactly on (gross - salvage), even when it
                # is also the first/only pending row of a full useful life.
                amount = flt(target_total - accum, precision)
            elif idx == 0:
                amount, _days, _months = _get_pro_rata_amt(
                    row, full_amt, period_from, schedule_row.schedule_date
                )
                # Never charge more than one frequency period in the first row
                amount = flt(min(amount, full_amt), precision)
            else:
                amount = flt(full_amt, precision)

            remaining = flt(target_total - accum, precision)
            if amount > remaining:
                amount = remaining
            if amount < 0:
                amount = 0

            schedule_row.depreciation_amount = amount
            accum = flt(accum + amount, precision)
            schedule_row.accumulated_depreciation_amount = accum

        self._drop_empty_pending_rows(pending)

    def _drop_empty_pending_rows(self, pending):
        """Remove pending rows left with no amount once the asset is written off.

        ERPNext 16 spreads the remaining value evenly over every remaining
        period, so it always creates all of them. Charging the full period
        amount instead uses the value up early when the opening accumulated
        depreciation is more than the opening periods account for, and the
        rows after that point would post empty journal entries.
        """
        rows = self.get("depreciation_schedule") or []
        for schedule_row in pending:
            if flt(schedule_row.depreciation_amount) <= 0:
                rows.remove(schedule_row)

    def _recalculates_bs_amounts(self, row):
        """Only Straight Line / Manual without daily or shift pro-rata are rebuilt."""
        if not row or row.get("depreciation_method") not in ("Straight Line", "Manual"):
            return False
        return not (cint(row.get("daily_prorata_based")) or cint(row.get("shift_based")))

    def sync_finance_book_start_to_first_pending(self, row, update_asset_finance_book_row=True):
        """Persist the first pending BS period end as depreciation_start_date.

        ERPNext 16 builds the schedule after the Asset and its finance books
        are written, and no longer saves the finance book row itself, so the
        date is stored here.
        """
        if not update_asset_finance_book_row or not row:
            return

        rows = self.get("depreciation_schedule") or []
        if not rows or any(r.get("journal_entry") for r in rows):
            return

        first_date = getdate(rows[0].schedule_date)
        row.depreciation_start_date = first_date
        if row.get("name") and not row.get("__islocal"):
            frappe.db.set_value(
                "Asset Finance Book",
                row.name,
                "depreciation_start_date",
                first_date,
                update_modified=False,
            )
