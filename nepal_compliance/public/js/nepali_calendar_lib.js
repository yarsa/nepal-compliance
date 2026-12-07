(function (global, factory) {
  typeof exports === "object" && typeof module !== "undefined"
    ? factory(
        exports,
        require("react"),
        require("nepali-date"),
        require("react-dom/client"),
      )
    : typeof define === "function" && define.amd
      ? define(["exports", "react", "nepali-date", "react-dom/client"], factory)
      : ((global =
          typeof globalThis !== "undefined" ? globalThis : global || self),
        factory(
          (global.NepaliCalendarLib = {}),
          global.React,
          global.NepaliDateLib,
          global.ReactDOM,
        ));
})(this, function (exports, React, nepaliDate, client) {
  "use strict";

  function r(e) {
    var t,
      f,
      n = "";
    if ("string" == typeof e || "number" == typeof e) n += e;
    else if ("object" == typeof e)
      if (Array.isArray(e)) {
        var o = e.length;
        for (t = 0; t < o; t++)
          e[t] && (f = r(e[t])) && (n && (n += " "), (n += f));
      } else for (f in e) e[f] && (n && (n += " "), (n += f));
    return n;
  }
  function clsx() {
    for (var e, t, f = 0, n = "", o = arguments.length; f < o; f++)
      (e = arguments[f]) && (t = r(e)) && (n && (n += " "), (n += t));
    return n;
  }

  const MONTH_START_INDEX = 0;
  const MONTH_END_INDEX = 11;

  // BS/AD view toggle; only changes how the calendar is shown
  const CALENDAR_TYPE_KEY = "nepal_compliance_picker_calendar";

  // the active type lives in memory; localStorage only remembers it across page loads
  let activeCalendarType = null;

  function getCalendarType() {
    if (activeCalendarType === null) {
      try {
        activeCalendarType =
          window.localStorage.getItem(CALENDAR_TYPE_KEY) === "AD" ? "AD" : "BS";
      } catch (e) {
        activeCalendarType = "BS";
      }
    }
    return activeCalendarType;
  }

  function setCalendarType(type) {
    activeCalendarType = type === "AD" ? "AD" : "BS";
    try {
      window.localStorage.setItem(CALENDAR_TYPE_KEY, activeCalendarType);
    } catch (e) {
      /* storage unavailable: the switch still works for this page */
    }
  }

  const pad2 = (n) => String(n).padStart(2, "0");
  const utcDate = (y, m, d) => new Date(Date.UTC(y, m, d));

  // AD "YYYY-MM-DD" of a NepaliDate. toAD() is UTC midnight, so read it with UTC
  // getters; format({calendar: "AD"}) uses local getters and gives the previous
  // day in time zones west of UTC.
  function toADString(nepaliDateValue) {
    const ad = nepaliDateValue.toAD();
    return `${ad.getUTCFullYear()}-${pad2(ad.getUTCMonth() + 1)}-${pad2(ad.getUTCDate())}`;
  }

  // AD range covered by the BS data
  let _adRange = null;
  function getAdRange() {
    if (!_adRange) {
      const { minYear, maxYear } = nepaliDate.NepaliCalendar;
      _adRange = {
        min: nepaliDate.bsToAd(minYear, 0, 1),
        max: nepaliDate.bsToAd(
          maxYear,
          11,
          nepaliDate.getMonthLength(maxYear, 11),
        ),
      };
    }
    return _adRange;
  }

  function clampAd(date) {
    const { min, max } = getAdRange();
    if (date < min) return min;
    if (date > max) return max;
    return date;
  }

  // BS parts of an AD date
  function bsPartsOf(adDate) {
    const bs = nepaliDate.adToBs(adDate);
    return { year: bs.year, monthIndex: bs.monthIndex, day: bs.day };
  }

  // same NepaliDate object the BS grid returns
  function nepaliDateFromAd(adDate) {
    const bs = bsPartsOf(adDate);
    return nepaliDate.NepaliDate.fromBS(
      `${bs.year}-${pad2(bs.monthIndex + 1)}-${pad2(bs.day)}`,
    );
  }

  function bsYearLabel(y1, y2) {
    const a = nepaliDate.formatNumber(y1, "ne");
    if (y1 === y2) return a;
    return `${a}/${nepaliDate.formatNumber(y2 % 100, "ne")}`;
  }

  function NepaliCalendarView({
    selectedDateAD,
    selectedDateBS,
    onSelect,
    onMonthChange,
    events,
    calendarType: calendarTypeProp,
  }) {
    const today = React.useMemo(() => new nepaliDate.NepaliDate(), []);
    const selectedNepaliDate = React.useMemo(() => {
      if (selectedDateBS) return nepaliDate.NepaliDate.fromBS(selectedDateBS);
      if (selectedDateAD) {
        const selectedAD = nepaliDate.NepaliDate.parse(
          selectedDateAD,
          "AD",
        ).toAD();
        if (selectedAD) return nepaliDate.NepaliDate.fromAD(selectedAD);
      }
      return null;
    }, [selectedDateBS, selectedDateAD]);
    const navigationDate =
      selectedNepaliDate !== null && selectedNepaliDate !== void 0
        ? selectedNepaliDate
        : today;
    const [currentYear, setCurrentYear] = React.useState(navigationDate.year);
    const [currentMonthIndex, setCurrentMonthIndex] = React.useState(
      navigationDate.monthIndex,
    );
    const [mode, setMode] = React.useState("day");
    // BS unless the caller asks for AD
    const calendarType = calendarTypeProp === "AD" ? "AD" : "BS";
    const navigationAD = React.useMemo(
      () =>
        nepaliDate.bsToAd(
          navigationDate.year,
          navigationDate.monthIndex,
          navigationDate.day,
        ),
      // eslint-disable-next-line react-hooks/exhaustive-deps
      [],
    );
    const [adYear, setAdYear] = React.useState(navigationAD.getUTCFullYear());
    const [adMonth, setAdMonth] = React.useState(navigationAD.getUTCMonth());
    // Create calendar for current year (only month requested is computed)
    const calendar = React.useMemo(
      () => new nepaliDate.NepaliCalendar(currentYear),
      [currentYear],
    );
    const monthData = React.useMemo(
      () => calendar.getMonth(currentMonthIndex),
      [calendar, currentMonthIndex],
    );
    const canGoPrev =
      currentYear > nepaliDate.NepaliCalendar.minYear ||
      currentMonthIndex > MONTH_START_INDEX;
    const canGoNext =
      currentYear < nepaliDate.NepaliCalendar.maxYear ||
      currentMonthIndex < MONTH_END_INDEX;
    const handlePrevMonth = React.useCallback(() => {
      if (!canGoPrev) return;
      let y = currentYear;
      let m = currentMonthIndex - 1;
      if (m < MONTH_START_INDEX) {
        m = MONTH_END_INDEX;
        y--;
      }
      setCurrentYear(y);
      setCurrentMonthIndex(m);
    }, [currentYear, currentMonthIndex, canGoPrev]);
    const handleNextMonth = React.useCallback(() => {
      if (!canGoNext) return;
      let y = currentYear;
      let m = currentMonthIndex + 1;
      if (m > MONTH_END_INDEX) {
        m = MONTH_START_INDEX;
        y++;
      }
      setCurrentYear(y);
      setCurrentMonthIndex(m);
    }, [currentYear, currentMonthIndex, canGoNext]);
    const handleYearSelect = React.useCallback((year) => {
      setCurrentYear(year);
      setMode("month");
    }, []);
    const handleMonthSelect = React.useCallback((month) => {
      setCurrentMonthIndex(month);
      setMode("day");
    }, []);
    const handleDateSelect = React.useCallback(
      (date) =>
        onSelect === null || onSelect === void 0 ? void 0 : onSelect(date),
      [onSelect],
    );
    const handleTodayClick = React.useCallback(() => {
      const today = new nepaliDate.NepaliDate();
      onSelect === null || onSelect === void 0 ? void 0 : onSelect(today);
      setCurrentYear(today.year);
      setCurrentMonthIndex(today.monthIndex);
      setMode("day");
    }, [today, onSelect]);
    const currentMonthStartADYear = React.useMemo(
      () => calendar.getMonthAdYear(currentMonthIndex),
      [calendar, currentMonthIndex],
    );
    React.useEffect(() => {
      if (!onMonthChange || !monthData || !monthData.days) return;
      const days = monthData.days.filter((day) => day && day.date);
      if (!days.length) return;
      onMonthChange({
        from_date: toADString(days[0].date),
        to_date: toADString(days[days.length - 1].date),
        year: currentYear,
        monthIndex: currentMonthIndex,
      });
    }, [monthData, currentYear, currentMonthIndex, onMonthChange]);
    if (calendarType === "AD") {
      return /*#__PURE__*/ React.createElement(NepaliCalendarADView, {
        year: adYear,
        month: adMonth,
        mode: mode,
        setMode: setMode,
        setYear: setAdYear,
        setMonth: setAdMonth,
        today: today,
        selectedBSString: selectedNepaliDate
          ? selectedNepaliDate.format({ format: "YYYY-MM-DD", calendar: "BS" })
          : undefined,
        onSelect: handleDateSelect,
      });
    }
    return /*#__PURE__*/ React.createElement(
      "div",
      {
        className: "calendar-wrapper",
        role: "application",
        "aria-label": "Nepali Calendar",
      },
      mode === "year" &&
        /*#__PURE__*/ React.createElement(CalendarYears, {
          currentYear: currentYear,
          onSelect: handleYearSelect,
          onBack: () => setMode("day"),
        }),
      mode === "month" &&
        /*#__PURE__*/ React.createElement(CalendarMonths, {
          currentMonth: currentMonthIndex,
          currentYear: currentYear,
          onSelect: handleMonthSelect,
          onBack: () => setMode("year"),
        }),
      mode === "day" &&
        /*#__PURE__*/ React.createElement(CalendarDays, {
          selectedADString:
            selectedNepaliDate === null || selectedNepaliDate === void 0
              ? void 0
              : selectedNepaliDate.format({
                  format: "YYYY-MM-DD",
                  calendar: "AD",
                }),
          weeks: chunkWeeks(monthData.days),
          today: today,
          monthAd: monthData.month.ad,
          monthNp: monthData.month.np,
          yearNp: nepaliDate.formatNumber(currentYear, "ne"),
          yearEn: currentYear,
          yearAd: currentMonthStartADYear,
          onClickPrev: handlePrevMonth,
          onClickNext: handleNextMonth,
          onClickYear: () => setMode("year"),
          onClickToday: handleTodayClick,
          onSelectDate: handleDateSelect,
          nextDisabled: !canGoNext,
          prevDisabled: !canGoPrev,
          events: events,
        }),
    );
  }
  // AD view: English numbers big, BS small
  function NepaliCalendarADView({
    year,
    month,
    mode,
    setMode,
    setYear,
    setMonth,
    today,
    selectedBSString,
    onSelect,
  }) {
    const range = getAdRange();
    const minY = range.min.getUTCFullYear();
    const minM = range.min.getUTCMonth();
    const maxY = range.max.getUTCFullYear();
    const maxM = range.max.getUTCMonth();
    const canGoPrev = year > minY || (year === minY && month > minM);
    const canGoNext = year < maxY || (year === maxY && month < maxM);

    const handlePrev = React.useCallback(() => {
      if (!canGoPrev) return;
      if (month === 0) {
        setYear(year - 1);
        setMonth(11);
      } else setMonth(month - 1);
    }, [year, month, canGoPrev]);
    const handleNext = React.useCallback(() => {
      if (!canGoNext) return;
      if (month === 11) {
        setYear(year + 1);
        setMonth(0);
      } else setMonth(month + 1);
    }, [year, month, canGoNext]);

    const handleTodayClick = React.useCallback(() => {
      const now = new Date();
      setYear(now.getFullYear());
      setMonth(now.getMonth());
      setMode("day");
      onSelect && onSelect(new nepaliDate.NepaliDate());
    }, [onSelect]);

    if (mode === "year") {
      const years = [];
      for (let y = maxY; y >= minY; y--) years.push(y);
      return /*#__PURE__*/ React.createElement(
        "div",
        { className: "calendar-wrapper", role: "application", "aria-label": "AD Calendar" },
        /*#__PURE__*/ React.createElement(ActionBar, {
          title: "Select year",
          onBack: () => setMode("day"),
        }),
        /*#__PURE__*/ React.createElement(
          "div",
          { className: "content-scroll" },
          /*#__PURE__*/ React.createElement(
            "div",
            { className: "year-grid" },
            years.map((y) =>
              /*#__PURE__*/ React.createElement(
                "button",
                {
                  key: y,
                  type: "button",
                  onClick: () => {
                    setYear(y);
                    // keep month within supported range
                    if (y === minY && month < minM) setMonth(minM);
                    if (y === maxY && month > maxM) setMonth(maxM);
                    setMode("month");
                  },
                  className: clsx("year", y === year && "current"),
                  "aria-label": `Year ${y}`,
                  "aria-current": y === year ? "date" : undefined,
                },
                y,
              ),
            ),
          ),
        ),
      );
    }

    if (mode === "month") {
      return /*#__PURE__*/ React.createElement(
        "div",
        { className: "calendar-wrapper", role: "application", "aria-label": "AD Calendar" },
        /*#__PURE__*/ React.createElement(ActionBar, {
          title: `${year} – Select month`,
          onBack: () => setMode("year"),
        }),
        /*#__PURE__*/ React.createElement(
          "div",
          { className: "content-scroll" },
          /*#__PURE__*/ React.createElement(
            "div",
            { className: "month-grid" },
            nepaliDate.MONTH_NAMES_EN_AD.map((name, index) => {
              const outOfRange =
                (year === minY && index < minM) || (year === maxY && index > maxM);
              const first = bsPartsOf(clampAd(utcDate(year, index, 1)));
              const last = bsPartsOf(clampAd(utcDate(year, index + 1, 0)));
              const bsLabel =
                first.monthIndex === last.monthIndex
                  ? nepaliDate.MONTH_SHORT_NE_BS[first.monthIndex]
                  : `${nepaliDate.MONTH_SHORT_NE_BS[first.monthIndex]}/${nepaliDate.MONTH_SHORT_NE_BS[last.monthIndex]}`;
              return /*#__PURE__*/ React.createElement(
                "button",
                {
                  key: index,
                  type: "button",
                  disabled: outOfRange,
                  onClick: () => {
                    setMonth(index);
                    setMode("day");
                  },
                  className: clsx("month", index === month && "current"),
                  "aria-label": name,
                  "aria-current": index === month ? "date" : undefined,
                },
                /*#__PURE__*/ React.createElement("p", { className: "np" }, name),
                /*#__PURE__*/ React.createElement("p", { className: "ad" }, bsLabel),
              );
            }),
          ),
        ),
      );
    }

    // day view
    const daysInMonth = utcDate(year, month + 1, 0).getUTCDate();
    const leading = utcDate(year, month, 1).getUTCDay();
    const cells = [];
    for (let i = 0; i < leading; i++) cells.push(null);
    for (let d = 1; d <= daysInMonth; d++) {
      const ad = utcDate(year, month, d);
      if (ad < range.min || ad > range.max) {
        cells.push({ day: d, disabled: true });
        continue;
      }
      const bs = bsPartsOf(ad);
      cells.push({
        day: d,
        ad: ad,
        bs: bs,
        bsString: `${bs.year}-${pad2(bs.monthIndex + 1)}-${pad2(bs.day)}`,
      });
    }
    const weeks = chunkWeeks(cells);

    const valid = cells.filter((c) => c && c.bs);
    const firstBs = valid.length ? valid[0].bs : null;
    const lastBs = valid.length ? valid[valid.length - 1].bs : null;
    const bsMonthLabel = firstBs
      ? firstBs.monthIndex === lastBs.monthIndex
        ? nepaliDate.MONTH_NAMES_NE_BS[firstBs.monthIndex]
        : `${nepaliDate.MONTH_NAMES_NE_BS[firstBs.monthIndex]}/${nepaliDate.MONTH_NAMES_NE_BS[lastBs.monthIndex]}`
      : "";
    const bsYear = firstBs ? bsYearLabel(firstBs.year, lastBs.year) : "";

    const navButton = (label, onClick, disabled, path) =>
      /*#__PURE__*/ React.createElement(
        "button",
        {
          type: "button",
          onClick: onClick,
          disabled: disabled,
          className: "month-button",
          "aria-label": label,
        },
        /*#__PURE__*/ React.createElement(
          "span",
          { className: "button-feedback" },
          /*#__PURE__*/ React.createElement(
            "svg",
            {
              xmlns: "http://www.w3.org/2000/svg",
              fill: "none",
              viewBox: "0 0 24 24",
              strokeWidth: "1.5",
              stroke: "currentColor",
            },
            /*#__PURE__*/ React.createElement("path", {
              strokeLinecap: "round",
              strokeLinejoin: "round",
              d: path,
            }),
          ),
        ),
      );

    return /*#__PURE__*/ React.createElement(
      "div",
      { className: "calendar-wrapper", role: "application", "aria-label": "AD Calendar" },
      /*#__PURE__*/ React.createElement(
        "div",
        { className: "days-header" },
        /*#__PURE__*/ React.createElement(
          "div",
          { className: "header-actions" },
          navButton("Previous month", handlePrev, !canGoPrev, "M15.75 19.5 8.25 12l7.5-7.5"),
          /*#__PURE__*/ React.createElement(
            "div",
            { className: "year-wrapper" },
            /*#__PURE__*/ React.createElement(
              "button",
              {
                type: "button",
                onClick: () => setMode("year"),
                className: "year-button",
                "aria-label": `Current year ${year}, click to change`,
              },
              /*#__PURE__*/ React.createElement("span", { className: "bs" }, year),
              /*#__PURE__*/ React.createElement("span", { className: "ad" }, "| ", bsYear),
              /*#__PURE__*/ React.createElement(
                "svg",
                {
                  xmlns: "http://www.w3.org/2000/svg",
                  fill: "none",
                  viewBox: "0 0 24 24",
                  strokeWidth: 1.5,
                  stroke: "currentColor",
                },
                /*#__PURE__*/ React.createElement("path", {
                  strokeLinecap: "round",
                  strokeLinejoin: "round",
                  d: "M8.25 15 12 18.75 15.75 15m-7.5-6L12 5.25 15.75 9",
                }),
              ),
            ),
          ),
          navButton("Next month", handleNext, !canGoNext, "m8.25 4.5 7.5 7.5-7.5 7.5"),
        ),
        /*#__PURE__*/ React.createElement(
          "div",
          { className: "selected-month" },
          /*#__PURE__*/ React.createElement(
            "p",
            { className: "np" },
            nepaliDate.MONTH_NAMES_EN_AD[month],
          ),
          /*#__PURE__*/ React.createElement("p", null, bsMonthLabel),
        ),
      ),
      /*#__PURE__*/ React.createElement(
        "div",
        { className: "week-days" },
        nepaliDate.WEEKDAY_SHORT_EN.map((day, index) =>
          /*#__PURE__*/ React.createElement(
            "span",
            {
              key: day,
              className: clsx("day", index === 6 && "holiday"),
              "aria-label": day,
            },
            day,
          ),
        ),
      ),
      /*#__PURE__*/ React.createElement(
        "div",
        { className: "days-grid", role: "grid" },
        weeks.map((week, weekIndex) =>
          /*#__PURE__*/ React.createElement(
            React.Fragment,
            { key: `week-${weekIndex}` },
            week.map((cell, dayIndex) => {
              if (!cell || cell.disabled) {
                return /*#__PURE__*/ React.createElement(
                  "div",
                  {
                    key: `day-${weekIndex}-${dayIndex}`,
                    className: "day empty",
                    role: "gridcell",
                  },
                  cell ? cell.day : null,
                );
              }
              const isToday =
                cell.bs.year === today.year &&
                cell.bs.monthIndex === today.monthIndex &&
                cell.bs.day === today.day;
              const isSelected = selectedBSString === cell.bsString;
              return /*#__PURE__*/ React.createElement(
                "button",
                {
                  key: `day-${weekIndex}-${dayIndex}`,
                  type: "button",
                  onClick: () => onSelect && onSelect(nepaliDateFromAd(cell.ad)),
                  className: clsx(
                    "day",
                    (dayIndex + 1) % 7 === 0 && "holiday",
                    isToday && "today",
                    isSelected && "selected",
                  ),
                  role: "gridcell",
                  "aria-label": `${year}-${pad2(month + 1)}-${pad2(cell.day)}`,
                  "aria-current": isToday ? "date" : undefined,
                  "aria-selected": isSelected,
                },
                isToday &&
                  /*#__PURE__*/ React.createElement("span", {
                    className: "today-indicator",
                    "aria-hidden": "true",
                  }),
                cell.day,
                /*#__PURE__*/ React.createElement(
                  "span",
                  { className: "ad", "aria-hidden": "true" },
                  nepaliDate.formatNumber(cell.bs.day, "ne"),
                ),
              );
            }),
          ),
        ),
      ),
      /*#__PURE__*/ React.createElement(
        "div",
        { className: "footer" },
        /*#__PURE__*/ React.createElement(
          "button",
          {
            onClick: handleTodayClick,
            type: "button",
            className: "today-button",
            "aria-label": "Go to today's date",
          },
          /*#__PURE__*/ React.createElement("span", null, "Today"),
        ),
      ),
    );
  }
  function chunkWeeks(days) {
    const weeks = [];
    for (let i = 0; i < days.length; i += 7) weeks.push(days.slice(i, i + 7));
    return weeks;
  }
  function CalendarYears({ currentYear, onSelect, onBack }) {
    const years = React.useMemo(() => {
      return [...nepaliDate.NepaliCalendar.years].reverse();
    }, []);
    return /*#__PURE__*/ React.createElement(
      "div",
      null,
      /*#__PURE__*/ React.createElement(ActionBar, {
        title:
          "\u0935\u0930\u094D\u0937 \u0930\u094B\u091C\u094D\u0928\u0941\u0939\u094B\u0938\u094D",
        onBack: onBack,
      }),
      /*#__PURE__*/ React.createElement(
        "div",
        {
          className: "content-scroll",
        },
        /*#__PURE__*/ React.createElement(
          "div",
          {
            className: "year-grid",
          },
          years.map((year) => {
            const isCurrent = year === currentYear;
            return /*#__PURE__*/ React.createElement(
              "button",
              {
                key: year,
                onClick: () => onSelect(year),
                type: "button",
                className: clsx("year", isCurrent && "current"),
                "aria-label": `Year ${year}`,
                "aria-current": isCurrent ? "date" : undefined,
              },
              nepaliDate.formatNumber(year, "ne"),
            );
          }),
        ),
      ),
    );
  }
  function CalendarMonths({ currentMonth, currentYear, onSelect, onBack }) {
    return /*#__PURE__*/ React.createElement(
      "div",
      null,
      /*#__PURE__*/ React.createElement(ActionBar, {
        title: `${nepaliDate.formatNumber(currentYear, "ne")} – महिना रोज्नुहोस्`,
        onBack: onBack,
      }),
      /*#__PURE__*/ React.createElement(
        "div",
        {
          className: "content-scroll",
        },
        /*#__PURE__*/ React.createElement(
          "div",
          {
            className: "month-grid",
          },
          nepaliDate.BS_MONTHS_WITH_AD.map((entry, index) => {
            const isCurrent = index === currentMonth;
            return /*#__PURE__*/ React.createElement(
              "button",
              {
                key: index,
                onClick: () => onSelect(index),
                type: "button",
                className: clsx("month", isCurrent && "current"),
                "aria-label": `${entry.np} (${entry.ad})`,
                "aria-current": isCurrent ? "date" : undefined,
              },
              /*#__PURE__*/ React.createElement(
                "p",
                {
                  className: "np",
                },
                entry.np,
              ),
              /*#__PURE__*/ React.createElement(
                "p",
                {
                  className: "ad",
                },
                entry.ad,
              ),
            );
          }),
        ),
      ),
    );
  }
  function CalendarDays({
    onClickYear,
    nextDisabled,
    prevDisabled,
    onClickNext,
    onClickPrev,
    onSelectDate,
    monthAd,
    monthNp,
    yearNp,
    yearEn,
    yearAd,
    weeks,
    today,
    selectedADString,
    onClickToday,
    events,
  }) {
    return /*#__PURE__*/ React.createElement(
      "div",
      null,
      /*#__PURE__*/ React.createElement(
        "div",
        {
          className: "days-header",
        },
        /*#__PURE__*/ React.createElement(
          "div",
          {
            className: "header-actions",
          },
          /*#__PURE__*/ React.createElement(
            "button",
            {
              type: "button",
              onClick: onClickPrev,
              disabled: prevDisabled,
              className: "month-button",
              "aria-label": "Previous month",
            },
            /*#__PURE__*/ React.createElement(
              "span",
              {
                className: "button-feedback",
              },
              /*#__PURE__*/ React.createElement(
                "svg",
                {
                  xmlns: "http://www.w3.org/2000/svg",
                  fill: "none",
                  viewBox: "0 0 24 24",
                  "strokeWidth": "1.5",
                  stroke: "currentColor",
                },
                /*#__PURE__*/ React.createElement("path", {
                  "stroke-linecap": "round",
                  "stroke-linejoin": "round",
                  d: "M15.75 19.5 8.25 12l7.5-7.5",
                }),
              ),
            ),
          ),
          /*#__PURE__*/ React.createElement(
            "div",
            {
              className: "year-wrapper",
            },
            /*#__PURE__*/ React.createElement(
              "button",
              {
                type: "button",
                onClick: onClickYear,
                className: "year-button",
                "aria-label": `Current year ${yearEn}, click to change`,
              },
              /*#__PURE__*/ React.createElement(
                "span",
                {
                  className: "bs",
                },
                yearNp,
              ),
              /*#__PURE__*/ React.createElement(
                "span",
                {
                  className: "ad",
                },
                "| ",
                yearAd,
              ),
              /*#__PURE__*/ React.createElement(
                "svg",
                {
                  xmlns: "http://www.w3.org/2000/svg",
                  fill: "none",
                  viewBox: "0 0 24 24",
                  strokeWidth: 1.5,
                  stroke: "currentColor",
                },
                /*#__PURE__*/ React.createElement("path", {
                  strokeLinecap: "round",
                  strokeLinejoin: "round",
                  d: "M8.25 15 12 18.75 15.75 15m-7.5-6L12 5.25 15.75 9",
                }),
              ),
            ),
          ),
          /*#__PURE__*/ React.createElement(
            "button",
            {
              type: "button",
              onClick: onClickNext,
              disabled: nextDisabled,
              className: "month-button",
              "aria-label": "Next month",
            },
            /*#__PURE__*/ React.createElement(
              "span",
              {
                className: "button-feedback",
              },
              /*#__PURE__*/ React.createElement(
                "svg",
                {
                  xmlns: "http://www.w3.org/2000/svg",
                  fill: "none",
                  viewBox: "0 0 24 24",
                  "strokeWidth": "1.5",
                  stroke: "currentColor",
                },
                /*#__PURE__*/ React.createElement("path", {
                  "stroke-linecap": "round",
                  "stroke-linejoin": "round",
                  d: "m8.25 4.5 7.5 7.5-7.5 7.5",
                }),
              ),
            ),
          ),
        ),
        /*#__PURE__*/ React.createElement(
          "div",
          {
            className: "selected-month",
          },
          /*#__PURE__*/ React.createElement(
            "p",
            {
              className: "np",
            },
            monthNp,
          ),
          /*#__PURE__*/ React.createElement("p", null, monthAd),
        ),
      ),
      /*#__PURE__*/ React.createElement(
        "div",
        {
          className: "week-days",
        },
        nepaliDate.WEEKDAY_SHORT_NE.map((day, index) =>
          /*#__PURE__*/ React.createElement(
            "span",
            {
              key: day,
              className: clsx("day", index === 6 && "holiday"),
              "aria-label": day,
            },
            day,
          ),
        ),
      ),
      /*#__PURE__*/ React.createElement(
        "div",
        {
          className: "days-grid",
          role: "grid",
        },
        weeks.map((week, weekIndex) =>
          /*#__PURE__*/ React.createElement(
            React.Fragment,
            {
              key: `week-${weekIndex}`,
            },
            week.map((day, dayIndex) => {
              if (!day) {
                return /*#__PURE__*/ React.createElement("div", {
                  key: `day-${weekIndex}-${dayIndex}`,
                  className: "day empty",
                  role: "gridcell",
                });
              }
              const isToday =
                day.date.year === today.year &&
                day.date.monthIndex === today.monthIndex &&
                day.date.day === today.day;
              const isSelected =
                selectedADString ===
                day.date.format({
                  format: "YYYY-MM-DD",
                  calendar: "AD",
                });
              const adDate = day.date.toAD();
              const adKey = [
                adDate.getUTCFullYear(),
                String(adDate.getUTCMonth() + 1).padStart(2, "0"),
                String(adDate.getUTCDate()).padStart(2, "0"),
              ].join("-");
              const rawEvent = events && events[adKey];
              const eventStatus =
                typeof rawEvent === "string"
                  ? rawEvent
                  : rawEvent && typeof rawEvent === "object"
                    ? rawEvent.status || null
                    : null;
              const leaveStatus =
                rawEvent && typeof rawEvent === "object"
                  ? rawEvent.leave_app_status || null
                  : null;
              const markers = {
                leave:
                  eventStatus === "On Leave" ||
                  eventStatus === "Leave Pending" ||
                  !!(rawEvent && rawEvent.leave),
                late: !!(rawEvent && rawEvent.late),
                early: !!(rawEvent && rawEvent.early),
                ooo: !!(rawEvent && rawEvent.ooo_required),
              };
              const statusClass = eventStatus
                ? `status-${String(eventStatus).toLowerCase().replace(/ /g, "-")}`
                : "";
              const hasMarkers =
                markers.leave || markers.late || markers.early || markers.ooo;
              return /*#__PURE__*/ React.createElement(
                "button",
                {
                  key: `day-${weekIndex}-${dayIndex}`,
                  type: "button",
                  onClick: () =>
                    onSelectDate === null || onSelectDate === void 0
                      ? void 0
                      : onSelectDate(day.date),
                  className: clsx(
                    "day",
                    (dayIndex + 1) % 7 === 0 && "holiday",
                    isToday && "today",
                    isSelected && "selected",
                    statusClass,
                    hasMarkers && "has-markers",
                  ),
                  "data-ad": adKey,
                  "data-status": eventStatus || "",
                  role: "gridcell",
                  "aria-label": `Nepali date ${day.date.format({
                    format: "YYYY-MM-DD",
                    calendar: "BS",
                  })}${eventStatus ? `, ${eventStatus}` : ""}`,
                  "aria-current": isToday ? "date" : undefined,
                  "aria-selected": isSelected,
                },
                isToday &&
                  /*#__PURE__*/ React.createElement("span", {
                    className: "today-indicator",
                    "aria-hidden": "true",
                  }),
                day.np,
                /*#__PURE__*/ React.createElement(
                  "span",
                  {
                    className: "ad",
                    "aria-hidden": "true",
                  },
                  day.ad,
                ),
                hasMarkers &&
                  /*#__PURE__*/ React.createElement(
                    "span",
                    {
                      className: "day-markers",
                      "aria-hidden": "true",
                    },
                    markers.leave &&
                      /*#__PURE__*/ React.createElement("i", {
                        className: clsx(
                          "marker",
                          "leave",
                          leaveStatus === "Pending" && "pending",
                          leaveStatus === "Rejected" && "rejected",
                        ),
                        title: `Leave${leaveStatus ? ` ${leaveStatus.toLowerCase()}` : ""}`,
                      }),
                    markers.late &&
                      /*#__PURE__*/ React.createElement("i", {
                        className: "marker late",
                        title: "Late",
                      }),
                    markers.early &&
                      /*#__PURE__*/ React.createElement("i", {
                        className: "marker early",
                        title: "Early exit",
                      }),
                    markers.ooo &&
                      /*#__PURE__*/ React.createElement("i", {
                        className: "marker ooo",
                        title: "Out of office form required",
                      }),
                  ),
              );
            }),
          ),
        ),
      ),
      /*#__PURE__*/ React.createElement(
        "div",
        {
          className: "footer",
        },
        /*#__PURE__*/ React.createElement(
          "button",
          {
            onClick: onClickToday,
            type: "button",
            className: "today-button",
            "aria-label": "Go to today's date",
          },
          /*#__PURE__*/ React.createElement("span", null, "\u0906\u091C"),
        ),
      ),
    );
  }
  function ActionBar({ title, onBack }) {
    return /*#__PURE__*/ React.createElement(
      "div",
      {
        className: "picker-action-bar",
      },
      /*#__PURE__*/ React.createElement(
        "button",
        {
          onClick: onBack,
          type: "button",
          className: "back-button",
        },
        /*#__PURE__*/ React.createElement(
          "svg",
          {
            xmlns: "http://www.w3.org/2000/svg",
            fill: "none",
            viewBox: "0 0 24 24",
            "strokeWidth": "1.5",
            stroke: "currentColor",
          },
          /*#__PURE__*/ React.createElement("path", {
            "stroke-linecap": "round",
            "stroke-linejoin": "round",
            d: "M15.75 19.5 8.25 12l7.5-7.5",
          }),
        ),
        /*#__PURE__*/ React.createElement("span", null, title),
      ),
    );
  }

  const roots = new WeakMap();
  function render(el, props) {
    if (!el) return;
    let root = roots.get(el);
    if (!root) {
      root = client.createRoot(el);
      roots.set(el, root);
    }
    root.render(
      /*#__PURE__*/ React.createElement(
        NepaliCalendarView,
        Object.assign({}, props),
      ),
    );
  }

  function unmount(el) {
    if (!el) return;
    const root = roots.get(el);
    if (root) {
      root.unmount();
      roots.delete(el);
    }
  }

  exports.NepaliCalendarView = NepaliCalendarView;
  exports.render = render;
  exports.getCalendarType = getCalendarType;
  exports.setCalendarType = setCalendarType;
  exports.toADString = toADString;
  exports.unmount = unmount;
});
