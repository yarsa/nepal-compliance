const DatePickerConfig = {
    // report filters that hold AD dates; Date controls already get the BS/AD picker
    FIELDS: ['from_nepali_date', 'to_nepali_date'],

    initializePickers() {
        this._initializePickerInputs();
    },

    _initializePickerInputs() {
        this.FIELDS.forEach(fieldname => {
            const input = $(`input[data-fieldname="${fieldname}"]`);
            if (!input.length) return;
            if (input.hasClass("nepali-picker-initialized")) return;
            // Date fields already have the BS/AD picker
            if (input.hasClass("has-nc-calendar-switch")) return;

            input.addClass("nepali-picker-initialized");
            this.setupInput(input);
            this.setupCalendarPopover(input);
        });
    },

    setupInput($input) {
        $input.attr("type", "text");

        if (!$input.parent().hasClass("picker-wrap")) {
            $input.wrap(`<div class="picker-wrap" style="position:relative;"></div>`);
        }

        const wrap = $input.parent();
        if (!wrap.find(".nepali-calendar-icon").length) {
            wrap.append(`
                <i class="fa fa-calendar nepali-calendar-icon"
                   style="position:absolute;right:8px;top:50%;transform:translateY(-50%);cursor:pointer;"></i>
            `);
        }

        wrap.find(".nepali-calendar-icon").on("click", () => {
            $input.trigger("focus");
        });
    },

    setupCalendarPopover($input) {
        NepaliCalendarLib.bind($input[0], () => {
            // the picker wants ISO BS; the input shows the display format, which may use month names
            const ad = $input.data("ad-value") || NepaliFunctions?.BS2AD?.($input.val());
            const initialBS = ad ? NepaliFunctions.AD2BS(ad, false) : undefined;

            const popover = NepaliCalendarLib.open($input[0], {
                selectedDateBS: initialBS,
                onSelect: (dateObj) => {
                    const bs = dateObj.format({ format: "YYYY-MM-DD", calendar: "BS" });
                    const ad = NepaliCalendarLib.toADString(dateObj);
                    const bsDisplay = NepaliFunctions?.AD2BS?.(ad) || bs;
                    $input.data("ad-value", ad);
                    $input.attr("data-ird-ad-value", ad);
                    $input.val(bsDisplay).trigger("change");
                    popover.close();
                }
            });
        });
    }
};
