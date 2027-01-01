function bsMonthStart(adIso) {
    const bs = NepaliDateLib.adToBs(new Date(`${adIso}T00:00:00Z`));
    return NepaliDateLib.bsToAd(bs.year, bs.monthIndex, 1).toISOString().slice(0, 10);
}

function setDefaultBsMonthStart(frm) {
    if (!frm.is_new() || frm.doc.start_date || frm.doc.payroll_entry || frappe.boot.use_ad_date) return;
    if (frm.doc.payroll_frequency && frm.doc.payroll_frequency !== 'Monthly') return;
    frm.set_value('start_date', bsMonthStart(frappe.datetime.get_today()));
}

let manualDateChange = false;
frappe.ui.form.on('Salary Slip', {
    onload: function(frm) {
        frappe.after_ajax(() => setDefaultBsMonthStart(frm));
    },

    payroll_frequency: function(frm) {
        if (frm.doc.docstatus !== 0) return;
        if (frm.doc.payroll_frequency === 'Monthly' && !frappe.boot.use_ad_date) {
            const start = bsMonthStart(frm.doc.start_date || frappe.datetime.get_today());
            if (start !== frm.doc.start_date) {
                frm.set_value('start_date', start);
                return;
            }
        }
        if (frm.doc.start_date) frm.trigger('set_end_date');
    },

    refresh: function(frm) {
        frm.set_df_property('nepali_start_date', 'hidden', 1);
        frm.set_df_property('nepali_end_date', 'hidden', 1);
 
        calculate_selected_earnings(frm);
    },
    employee: function(frm) {
        try {
            if (!frm.doc.employee || !frm.doc.__islocal) return;
            const setupSalaryStructure = () => {
                return new Promise((resolve) => {
                    frappe.call({
                        method: 'frappe.client.get_value',
                        args: {
                            doctype: 'Salary Structure Assignment',
                            filters: { employee: frm.doc.employee, docstatus: 1 },
                            fieldname: ['salary_structure']
                        },
                        callback: r => {
                            if (!r.message?.salary_structure) {
                                resolve();
                                return;
                            }
                            
                            frappe.call({
                                method: 'frappe.client.get',
                                args: {
                                    doctype: 'Salary Structure',
                                    name: r.message.salary_structure
                                },
                                callback: r => {
                                    if (!r.message) {
                                        resolve();
                                        return;
                                    }
                                    calculate_selected_earnings(frm);
                                    const currentTaxableSalary = frm.doc.taxable_salary || 0;
                                    const taxComponents = (r.message.deductions || [])
                                        .filter(c => ['Income Tax Unmarried', 'Income Tax Married'].includes(c.salary_component));
                                    const processComponents = async () => {
                                        for (const component of taxComponents) {
                                            const exists = frm.doc.deductions?.some(d =>
                                                d.salary_component === component.salary_component
                                            );
                                            if (!exists && component.amount_based_on_formula && component.formula) {
                                                await addTaxComponent(component, currentTaxableSalary);
                                            }
                                        }
                                    };
                                    processComponents().then(resolve);
                                }
                            });
                        }
                    });
                });
            };

            const addTaxComponent = (component, taxableSalary) => {
                return new Promise((resolve) => {
                    const child = frm.add_child('deductions');
                    child.salary_component = component.salary_component;
                    child.amount_based_on_formula = 1;
                    child.formula = component.formula;
                    
                    frappe.call({
                        method: 'nepal_compliance.utils.evaluate_tax_formula',
                        args: {
                            formula: component.formula,
                            taxable_salary: taxableSalary
                        },
                        callback: (result) => {
                            if (result.message !== undefined) {
                                frappe.model.set_value(child.doctype, child.name, 'taxable_salary', taxableSalary)
                                    .then(() => frappe.model.set_value(child.doctype, child.name, 'amount', result.message))
                                    .then(() => frm.refresh_field('deductions'))
                                    .then(resolve);
                            } else {
                                resolve();
                            }
                        }
                    });
                });
            };

            const processDateTriggers = async () => {
                if (frm.doc.start_date) {
                    await new Promise(resolve => {
                        frm.trigger('start_date');
                        setTimeout(resolve, 300); 
                    });
                }
                
                if (frm.doc.end_date) {
                    await new Promise(resolve => {
                        frm.trigger('end_date');
                        setTimeout(resolve, 300); 
                    });
                }
            };

            processDateTriggers()
                .then(() => setupSalaryStructure())
                .catch(error => {
                    frappe.msgprint(__('Error processing salary components'));
                });
    
        } catch (error) {
            frappe.msgprint(__('Error adding tax components'));
        }
    },
 
    start_date(frm) {
        if (frm.doc.start_date) {
            const nepaliStartDate = NepaliFunctions.AD2BS(frm.doc.start_date);
            frappe.model.set_value(frm.doctype, frm.docname, "nepali_start_date", nepaliStartDate);
            frm.refresh_field('nepali_start_date');
        }
    },
 
    end_date(frm) {
        if (frm.doc.end_date) {
            const nepaliEndDate = NepaliFunctions.AD2BS(frm.doc.end_date);
            frappe.model.set_value(frm.doctype, frm.docname, "nepali_end_date", nepaliEndDate);
            frm.refresh_field('nepali_end_date');
        }
    },
    nepali_start_date(frm) {
        if (frm.doc.nepali_start_date) {
            const startDate = NepaliFunctions.BS2AD(frm.doc.nepali_start_date);
            frappe.model.set_value(frm.doctype, frm.docname, "start_date", startDate);
            frm.refresh_field('start_date');
        }
    },
    nepali_end_date(frm) {
        if (frm.doc.nepali_end_date) {
            const endDate = NepaliFunctions.BS2AD(frm.doc.nepali_end_date);
            frappe.model.set_value(frm.doctype, frm.docname, "end_date", endDate);
            frm.refresh_field('end_date');
        }
    }
});
 
frappe.ui.form.on('Salary Detail', {
    amount: function(frm) {
        calculate_selected_earnings(frm);
    },
    salary_component: function(frm) {
        calculate_selected_earnings(frm);
    },
    earnings_remove: function(frm) {
        calculate_selected_earnings(frm);
    },
    deductions_remove: function(frm) {
        calculate_selected_earnings(frm);
    }
});
 
let calculationCounter = 0;
function calculate_selected_earnings(frm) {
    let total_selected_earnings = 0;
    let total_deductions = 0;
    
    const selected_components = [
        "Basic Salary", "Other Allowance", "Employee Grade Amount", "Blog Allowance", "Earning Adjustment","Overtime", "Gratuity", 
        "Provident Fund Employer", "Employer's Contribution SSF", 
    ];
    
    const deduction_components = [
        "Provident Fund Employee", "Insurance", "Leave and Late Deduction", "CIT", "Previous Month Adjustment Deduction",
        "Gratuity Deduction", "Employee's Contribution SSF", "Employer's Contribution SSF Deduction",
        "Deduction Adjustment", "Provident Fund Employer Deduction"
    ];
    
    frm.doc.earnings.forEach(function(row) {
        if (selected_components.includes(row.salary_component)) {
            total_selected_earnings += flt(row.amount || 0);
        }
    });
    
    frm.doc.deductions.forEach(function(row) {
        if (deduction_components.includes(row.salary_component)) {
            total_deductions += flt(row.amount || 0);
        }
    });
    
    let taxable_salary = flt(total_selected_earnings) - flt(total_deductions);
    frm.set_value('taxable_salary', taxable_salary);
}
