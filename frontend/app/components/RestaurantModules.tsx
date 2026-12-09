"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { apiRequest } from "../lib/api";
import { useLanguage } from "../lib/i18n";

type InventoryItem = {
  id: number;
  name: string;
  unit: string;
  quantity: number;
  low_stock_threshold: number;
  low_stock: boolean;
  is_active: boolean;
  unit_cost: number | null;
};
type StockMovement = {
  id: number;
  item_id: number;
  delta: number;
  reason: string;
  created_at: string;
  created_by_account_id: number | null;
};
type Expense = { id: number; category: string; amount: number; incurred_on: string; notes: string; is_void: boolean };
type FinanceSummary = {
  start_date: string;
  end_date: string;
  completed_orders: number;
  revenue: number;
  expenses: number;
  profit_before_tax: number;
  average_completed_order: number;
  expense_items: Expense[];
};
type StaffMember = {
  account_id: number;
  email: string;
  full_name: string;
  job_title: string;
  staff_role: "manager" | "chef" | "server" | "cashier";
  permissions: string[];
  is_active: boolean;
};
type RestaurantSettings = {
  configured: boolean;
  name: string;
  address: string;
  phone: string;
  email: string;
  currency: string;
  timezone: string;
  opening_hours: string;
  brand_start: string;
  brand_end: string;
  brand_accent: string;
};

const localeFor = (language: "ru" | "en" | "kk") => language === "kk" ? "kk-KZ" : language === "ru" ? "ru-RU" : "en-US";
const money = (value: number, language: "ru" | "en" | "kk") => new Intl.NumberFormat(localeFor(language), {
  style: "currency", currency: "KZT", maximumFractionDigits: 0,
}).format(value).replace("KZT", "₸");
const unitCostLabel = (value: number | null, language: "ru" | "en" | "kk", translate: (message: string) => string) => value === null
  ? translate("Not set")
  : `${new Intl.NumberFormat(localeFor(language), { maximumFractionDigits: 2 }).format(value)} ₸`;
const today = () => new Date().toISOString().slice(0, 10);
const firstOfMonth = () => `${today().slice(0, 7)}-01`;

function SectionHeading({ eyebrow, title, description }: { eyebrow: string; title: string; description: string }) {
  return <div className="page-heading"><div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{description}</p></div></div>;
}

function ModuleMessage({ error, notice }: { error: string; notice: string }) {
  const { t } = useLanguage();
  return <>{error && <div className="error-banner" role="alert">{t(error)}</div>}{notice && <div className="notice" role="status">{t(notice)}</div>}</>;
}

export function InventoryModule() {
  const { t, language } = useLanguage();
  const [items, setItems] = useState<InventoryItem[]>([]);
  const [movements, setMovements] = useState<StockMovement[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [name, setName] = useState("");
  const [unit, setUnit] = useState("kg");
  const [threshold, setThreshold] = useState("1");
  const [unitCost, setUnitCost] = useState("");
  const [startingQuantity, setStartingQuantity] = useState("0");
  const [delta, setDelta] = useState("");
  const [reason, setReason] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const refresh = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [inventory, history] = await Promise.all([
        apiRequest<InventoryItem[]>("/inventory"),
        apiRequest<StockMovement[]>("/inventory/movements?limit=30"),
      ]);
      setItems(inventory);
      setMovements(history);
      setSelectedId((current) => current && inventory.some((item) => item.id === current)
        ? current : inventory[0]?.id ?? null);
    } catch (requestError) {
      setError(t(requestError instanceof Error ? requestError.message : "Could not load inventory."));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => { void refresh(); }, [refresh]);

  async function submitItem(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError(""); setNotice("");
    try {
      if (editingId === null) {
        await apiRequest<InventoryItem>("/inventory", {
          method: "POST",
          body: JSON.stringify({
            name, unit, low_stock_threshold: Number(threshold),
            starting_quantity: Number(startingQuantity),
            unit_cost: unitCost.trim() ? Number(unitCost) : null,
          }),
        });
        setNotice(t("Inventory item added with an opening stock record."));
      } else {
        await apiRequest<InventoryItem>(`/inventory/${editingId}`, {
          method: "PUT",
          body: JSON.stringify({
            name, unit, low_stock_threshold: Number(threshold),
            is_active: true,
            unit_cost: unitCost.trim() ? Number(unitCost) : null,
          }),
        });
        setNotice(t("Inventory item updated."));
      }
      setEditingId(null); setName(""); setUnit("kg"); setThreshold("1"); setStartingQuantity("0"); setUnitCost("");
      await refresh();
    } catch (requestError) {
      setError(t(requestError instanceof Error ? requestError.message : "Could not save the inventory item."));
    } finally {
      setBusy(false);
    }
  }

  async function addMovement(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (selectedId === null) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await apiRequest<StockMovement>(`/inventory/${selectedId}/movements`, {
        method: "POST",
        body: JSON.stringify({ delta: Number(delta), reason }),
      });
      setDelta(""); setReason(""); setNotice(t("Stock movement recorded."));
      await refresh();
    } catch (requestError) {
      setError(t(requestError instanceof Error ? requestError.message : "Could not record the stock movement."));
    } finally {
      setBusy(false);
    }
  }

  async function archiveItem(item: InventoryItem) {
    if (!window.confirm(t("Archive {name}? Movement history will be retained.", {name:item.name}))) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await apiRequest<void>(`/inventory/${item.id}`, { method: "DELETE" });
      setNotice(t("Inventory item archived; its movement history is retained."));
      await refresh();
    } catch (requestError) {
      setError(t(requestError instanceof Error ? requestError.message : "Could not archive the item."));
    } finally {
      setBusy(false);
    }
  }

  function editItem(item: InventoryItem) {
    setEditingId(item.id); setName(item.name); setUnit(item.unit);
    setThreshold(String(item.low_stock_threshold)); setUnitCost(item.unit_cost === null ? "" : String(item.unit_cost)); setSelectedId(item.id);
  }

  const itemNames = new Map(items.map((item) => [item.id, item.name]));
  return <>
    <SectionHeading eyebrow={t("RESTAURANT OPERATIONS / STOCK")} title={t("Inventory")} description={t("Track ingredient quantities, receive stock, and review every adjustment.")}/>
    <ModuleMessage error={error} notice={notice}/>
    <div className="module-metrics">
      <article className="metric-card"><span>{t("Active ingredients")}</span><strong>{items.length}</strong><small>{t("Current inventory list")}</small></article>
      <article className="metric-card"><span>{t("Low-stock alerts")}</span><strong>{items.filter((item) => item.low_stock).length}</strong><small>{t("At or below reorder threshold")}</small></article>
      <article className="metric-card"><span>{t("Recent movements")}</span><strong>{movements.length}</strong><small>{t("Most recent 30 records")}</small></article>
    </div>
    <div className="module-grid">
      <section className="panel module-panel">
        <div className="panel-head"><div><h3>{t(editingId === null ? "Add an ingredient" : "Edit ingredient")}</h3><p>{t("Quantities change only through recorded stock movements.")}</p></div></div>
        <form className="module-form" onSubmit={submitItem}>
          <label className="field-label">{t("Ingredient name")}<input value={name} onChange={(event) => setName(event.target.value)} required maxLength={140}/></label>
          <div className="module-form-row">
            <label className="field-label">{t("Unit")}<input value={unit} onChange={(event) => setUnit(event.target.value)} required maxLength={30} placeholder="kg, L, pcs"/></label>
            <label className="field-label">{t("Low-stock threshold")}<input type="number" value={threshold} onChange={(event) => setThreshold(event.target.value)} min="0" step="any" required/></label>
          </div>
          <label className="field-label">{t("Current unit cost (₸ per unit)")}<input type="number" value={unitCost} onChange={(event) => setUnitCost(event.target.value)} min="0" step="any" placeholder={t("Optional; used for current recipe estimates")}/></label>
          {editingId === null && <label className="field-label">{t("Opening quantity")}<input type="number" value={startingQuantity} onChange={(event) => setStartingQuantity(event.target.value)} min="0" step="any" required/></label>}
          <div className="module-actions">
            <button type="submit" className="button dark" disabled={busy}>{busy ? t("Saving…") : editingId === null ? t("Add ingredient") : t("Save ingredient")}</button>
            {editingId !== null && <button type="button" className="button outline" onClick={() => {setEditingId(null);setName("");setUnit("kg");setThreshold("1");setUnitCost("");}}>{t("Cancel")}</button>}
          </div>
        </form>
      </section>
      <section className="panel module-panel">
        <div className="panel-head"><div><h3>{t("Record stock movement")}</h3><p>{t("Use a positive quantity for stock-in or negative for usage/waste.")}</p></div></div>
        <form className="module-form" onSubmit={addMovement}>
          <label className="field-label">{t("Ingredient")}<select value={selectedId ?? ""} onChange={(event) => setSelectedId(event.target.value ? Number(event.target.value) : null)} required>
            <option value="">{t("Choose an ingredient")}</option>{items.map((item) => <option value={item.id} key={item.id}>{item.name} · {item.quantity} {item.unit}</option>)}
          </select></label>
          <div className="module-form-row">
            <label className="field-label">{t("Quantity change")}<input type="number" value={delta} onChange={(event) => setDelta(event.target.value)} step="any" required placeholder="+5 or -1"/></label>
            <label className="field-label">{t("Reason")}<input value={reason} onChange={(event) => setReason(event.target.value)} required maxLength={240} placeholder={t("Delivery, prep, waste…")}/></label>
          </div>
          <button type="submit" className="button dark" disabled={busy || selectedId === null}>{t("Record movement")}</button>
        </form>
      </section>
    </div>
    <section className="panel module-panel">
      <div className="panel-head"><div><h3>{t("Current stock")}</h3><p>{t("Low-stock indicators use the thresholds saved per item.")}</p></div><span className="tiny-badge">{items.length} {t("ITEMS")}</span></div>
      {loading ? <p className="loading-line">{t("Loading inventory…")}</p> : items.length === 0 ? <p className="empty-cell">{t("No inventory items yet. Add the first ingredient above.")}</p> :
        <div className="table-scroll"><table><thead><tr><th>{t("INGREDIENT")}</th><th>{t("ON HAND")}</th><th>{t("REORDER AT")}</th><th>{t("UNIT COST")}</th><th>{t("STATUS")}</th><th>{t("ACTIONS")}</th></tr></thead><tbody>
          {items.map((item) => <tr key={item.id}><td>{item.name}</td><td>{item.quantity} {item.unit}</td><td>{item.low_stock_threshold} {item.unit}</td><td>{unitCostLabel(item.unit_cost, language, t)} / {item.unit}</td><td><span className={`availability-pill ${item.low_stock ? "off" : "on"}`}>{t(item.low_stock ? "Low stock" : "In stock")}</span></td><td><div className="table-actions"><button type="button" className="text-button" onClick={() => editItem(item)}>{t("Edit")}</button><button type="button" className="text-button archive-action" disabled={busy} onClick={() => void archiveItem(item)}>{t("Archive")}</button></div></td></tr>)}
        </tbody></table></div>}
    </section>
    <section className="panel module-panel">
      <div className="panel-head"><div><h3>{t("Stock movement history")}</h3><p>{t("Opening balances, deliveries, usage, and adjustments.")}</p></div></div>
      {movements.length === 0 ? <p className="empty-cell">{t("Movements will appear after stock is recorded.")}</p> :
        <div className="movement-list">{movements.map((movement) => <div className="movement-row" key={movement.id}>
          <div><b>{itemNames.get(movement.item_id) ?? `${t("Item")} #${movement.item_id}`}</b><small>{t(movement.reason)} · {new Date(movement.created_at).toLocaleString(language === "kk" ? "kk-KZ" : language === "ru" ? "ru-RU" : "en-US")}</small></div>
          <strong className={movement.delta < 0 ? "movement-negative" : "movement-positive"}>{movement.delta > 0 ? "+" : ""}{movement.delta}</strong>
        </div>)}</div>}
    </section>
  </>;
}

export function FinanceModule() {
  const { t, language } = useLanguage();
  const [startDate, setStartDate] = useState(firstOfMonth);
  const [endDate, setEndDate] = useState(today);
  const [summary, setSummary] = useState<FinanceSummary | null>(null);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [category, setCategory] = useState("");
  const [amount, setAmount] = useState("");
  const [incurredOn, setIncurredOn] = useState(today);
  const [notes, setNotes] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const refresh = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const result = await apiRequest<FinanceSummary>(`/finance/summary?start_date=${startDate}&end_date=${endDate}`);
      setSummary(result);
    } catch (requestError) {
      setError(t(requestError instanceof Error ? requestError.message : "Could not load the finance report."));
    } finally {
      setLoading(false);
    }
  }, [startDate, endDate, t]);
  useEffect(() => { void refresh(); }, [refresh]);

  function editExpense(expense: Expense) {
    setEditingId(expense.id); setCategory(expense.category); setAmount(String(expense.amount));
    setIncurredOn(expense.incurred_on); setNotes(expense.notes);
  }
  function resetForm() {
    setEditingId(null); setCategory(""); setAmount(""); setIncurredOn(today()); setNotes("");
  }
  async function submitExpense(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(""); setNotice("");
    const payload = JSON.stringify({category, amount:Number(amount), incurred_on:incurredOn, notes});
    try {
      await apiRequest<Expense>(editingId === null ? "/expenses" : `/expenses/${editingId}`, {
        method:editingId === null ? "POST" : "PUT", body:payload,
      });
      setNotice(t(editingId === null ? "Expense recorded." : "Expense updated."));
      resetForm(); await refresh();
    } catch (requestError) {
      setError(t(requestError instanceof Error ? requestError.message : "Could not save the expense."));
    } finally { setBusy(false); }
  }
  async function voidExpense(expense: Expense) {
    if (!window.confirm(t("Void the {amount} {category} expense? The audit record will be retained.", {amount:money(expense.amount,language),category:expense.category}))) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await apiRequest<void>(`/expenses/${expense.id}`, {method:"DELETE"});
      setNotice(t("Expense voided; the audit record was retained.")); await refresh();
    } catch (requestError) {
      setError(t(requestError instanceof Error ? requestError.message : "Could not void the expense."));
    } finally { setBusy(false); }
  }

  return <>
    <SectionHeading eyebrow={t("RESTAURANT OPERATIONS / FINANCE")} title={t("Finance & analytics")} description={t("Review completed sales and recorded expenses. Results use only data entered in Gastro ai.")}/>
    <ModuleMessage error={error} notice={notice}/>
    <div className="report-toolbar"><div><b>{t("Reporting period")}</b><small>{t("Completed orders and non-void expenses")}</small></div><div className="date-range"><label>{t("From")}<input type="date" value={startDate} onChange={(event) => setStartDate(event.target.value)}/></label><label>{t("To")}<input type="date" value={endDate} onChange={(event) => setEndDate(event.target.value)}/></label></div></div>
    <div className="module-metrics finance-metrics">
      <article className="metric-card"><span>{t("Recorded revenue")}</span><strong>{money(summary?.revenue ?? 0,language)}</strong><small>{t("Completed orders only")}</small></article>
      <article className="metric-card"><span>{t("Recorded expenses")}</span><strong>{money(summary?.expenses ?? 0,language)}</strong><small>{t("Non-void expense entries")}</small></article>
      <article className="metric-card"><span>{t("Profit before tax")}</span><strong>{money(summary?.profit_before_tax ?? 0,language)}</strong><small>{t("Revenue less recorded expenses")}</small></article>
      <article className="metric-card"><span>{t("Average completed order")}</span><strong>{money(summary?.average_completed_order ?? 0,language)}</strong><small>{summary?.completed_orders ?? 0} {t("completed orders")}</small></article>
    </div>
    <div className="module-grid">
      <section className="panel module-panel">
        <div className="panel-head"><div><h3>{t(editingId === null ? "Record an expense" : "Edit expense")}</h3><p>{t("Voiding preserves the audit trail.")}</p></div></div>
        <form className="module-form" onSubmit={submitExpense}>
          <label className="field-label">{t("Category")}<input value={category} onChange={(event) => setCategory(event.target.value)} required maxLength={80} placeholder={t("Food supplies, rent, utilities")}/></label>
          <div className="module-form-row"><label className="field-label">{t("Amount (₸)")}<input type="number" value={amount} onChange={(event) => setAmount(event.target.value)} min="0.01" step="any" required/></label><label className="field-label">{t("Date")}<input type="date" value={incurredOn} onChange={(event) => setIncurredOn(event.target.value)} required/></label></div>
          <label className="field-label">{t("Notes")}<textarea value={notes} onChange={(event) => setNotes(event.target.value)} rows={3} maxLength={2000}/></label>
          <div className="module-actions"><button type="submit" className="button dark" disabled={busy}>{busy?t("Saving…"):editingId===null?t("Add expense"):t("Save expense")}</button>{editingId!==null&&<button type="button" className="button outline" onClick={resetForm}>{t("Cancel")}</button>}</div>
        </form>
      </section>
      <section className="panel module-panel">
        <div className="panel-head"><div><h3>{t("Expense ledger")}</h3><p>{startDate} — {endDate}</p></div><span className="tiny-badge">{summary?.expense_items.length ?? 0} {t("RECORDS")}</span></div>
        {loading ? <p className="loading-line">{t("Loading finance data…")}</p> : !summary?.expense_items.length ? <p className="empty-cell">{t("No expenses recorded in this period.")}</p> :
          <div className="expense-list">{summary.expense_items.map((expense) => <article className="expense-row" key={expense.id}>
            <div><b>{t(expense.category)}</b><small>{expense.incurred_on}{expense.notes ? ` · ${expense.notes}` : ""}</small></div><strong>{money(expense.amount,language)}</strong>
            <div className="table-actions"><button type="button" className="text-button" onClick={() => editExpense(expense)}>{t("Edit")}</button><button type="button" className="text-button archive-action" disabled={busy} onClick={() => void voidExpense(expense)}>{t("Void")}</button></div>
          </article>)}</div>}
      </section>
    </div>
    <p className="module-disclaimer">{t("Finance totals exclude unrecorded costs, refunds, tax, payroll, payment fees, and inventory valuation. They are operational summaries, not accounting statements.")}</p>
  </>;
}

const STAFF_ROLES: StaffMember["staff_role"][] = ["manager","chef","server","cashier"];
export function StaffModule({ accountId }: { accountId: number }) {
  const { t } = useLanguage();
  const [members, setMembers] = useState<StaffMember[]>([]);
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [jobTitle, setJobTitle] = useState("");
  const [staffRole, setStaffRole] = useState<StaffMember["staff_role"]>("server");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const refresh = useCallback(async () => {
    setLoading(true); setError("");
    try { setMembers(await apiRequest<StaffMember[]>("/staff")); }
    catch (requestError) { setError(t(requestError instanceof Error ? requestError.message : "Could not load staff.")); }
    finally { setLoading(false); }
  }, [t]);
  useEffect(() => { void refresh(); }, [refresh]);

  async function createStaff(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(""); setNotice("");
    try {
      await apiRequest<StaffMember>("/staff", {
        method:"POST", body:JSON.stringify({full_name:fullName,email,password,job_title:jobTitle,staff_role:staffRole}),
      });
      setFullName(""); setEmail(""); setPassword(""); setJobTitle("");
      setNotice(t("Staff account created. Share the temporary password securely.")); await refresh();
    } catch (requestError) {
      setError(t(requestError instanceof Error ? requestError.message : "Could not create the staff account."));
    } finally { setBusy(false); }
  }
  function changeMember(account: StaffMember) {
    setMembers((current) => current.map((member) => member.account_id === account.account_id ? account : member));
  }
  async function saveMember(member: StaffMember) {
    setBusy(true); setError(""); setNotice("");
    try {
      const updated = await apiRequest<StaffMember>(`/staff/${member.account_id}`, {
        method:"PUT",
        body:JSON.stringify({
          full_name:member.full_name,job_title:member.job_title,
          staff_role:member.staff_role,is_active:member.is_active,
        }),
      });
      setMembers((current) => current.map((entry) => entry.account_id === updated.account_id ? updated : entry));
      setNotice(t("{name}'s staff profile was saved.", {name:updated.full_name}));
    } catch (requestError) {
      setError(t(requestError instanceof Error ? requestError.message : "Could not save the staff profile."));
    } finally { setBusy(false); }
  }

  return <>
    <SectionHeading eyebrow={t("RESTAURANT OPERATIONS / TEAM")} title={t("Staff administration")} description={t("Manage staff access, job roles, and the permissions attached to each role.")}/>
    <ModuleMessage error={error} notice={notice}/>
    <div className="module-grid staff-grid">
      <section className="panel module-panel">
        <div className="panel-head"><div><h3>{t("Add a staff member")}</h3><p>{t("New accounts must use a unique email and a 12-character password.")}</p></div></div>
        <form className="module-form" onSubmit={createStaff}>
          <label className="field-label">{t("Full name")}<input value={fullName} onChange={(event) => setFullName(event.target.value)} required maxLength={120}/></label>
          <label className="field-label">{t("Email")}<input type="email" value={email} onChange={(event) => setEmail(event.target.value)} required maxLength={180}/></label>
          <label className="field-label">{t("Temporary password")}<input type="password" value={password} onChange={(event) => setPassword(event.target.value)} required minLength={12} maxLength={128} autoComplete="new-password"/></label>
          <div className="module-form-row"><label className="field-label">{t("Job title")}<input value={jobTitle} onChange={(event) => setJobTitle(event.target.value)} maxLength={80} placeholder={t("Head chef")}/></label>
            <label className="field-label">{t("Role")}<select value={staffRole} onChange={(event) => setStaffRole(event.target.value as StaffMember["staff_role"])}>{STAFF_ROLES.map((role) => <option key={role} value={role}>{t(role[0].toUpperCase()+role.slice(1))}</option>)}</select></label></div>
          <button type="submit" className="button dark" disabled={busy}>{busy?t("Creating…"):t("Create staff account")}</button>
        </form>
      </section>
      <section className="panel module-panel">
        <div className="panel-head"><div><h3>{t("Role permissions")}</h3><p>{t("Permissions are enforced by the backend on each management API.")}</p></div></div>
        <div className="permission-list">
          {STAFF_ROLES.map((role) => <div className="permission-row" key={role}><b>{t(role)}</b><span>{t(role==="manager"?"All modules":role==="chef"?"Menu, inventory":role==="server"?"Orders, customer profiles":"Orders, finance")}</span></div>)}
          <p>{t("Legacy staff accounts without a profile retain manager access until assigned a role.")}</p>
        </div>
      </section>
    </div>
    <section className="panel module-panel">
      <div className="panel-head"><div><h3>{t("Team directory")}</h3><p>{members.length} {t("staff accounts")}</p></div><span className="tiny-badge">{members.filter((member) => member.is_active).length} {t("ACTIVE")}</span></div>
      {loading ? <p className="loading-line">{t("Loading staff…")}</p> : members.length === 0 ? <p className="empty-cell">{t("No staff accounts found.")}</p> :
        <div className="staff-list">{members.map((member) => <article className="staff-row" key={member.account_id}>
          <div className="staff-row-heading"><div><b>{member.full_name}</b><small>{member.email}{member.account_id===accountId?` · ${t("You")}`:""}</small></div><span className={`availability-pill ${member.is_active?"on":"off"}`}>{t(member.is_active?"Active":"Disabled")}</span></div>
          <div className="staff-edit-grid">
            <label className="field-label">{t("Name")}<input value={member.full_name} onChange={(event) => changeMember({...member,full_name:event.target.value})} maxLength={120}/></label>
            <label className="field-label">{t("Job title")}<input value={member.job_title} onChange={(event) => changeMember({...member,job_title:event.target.value})} maxLength={80}/></label>
            <label className="field-label">{t("Role")}<select value={member.staff_role} onChange={(event) => changeMember({...member,staff_role:event.target.value as StaffMember["staff_role"]})}>{STAFF_ROLES.map((role) => <option value={role} key={role}>{t(role)}</option>)}</select></label>
            <label className="menu-check"><input type="checkbox" checked={member.is_active} onChange={(event) => changeMember({...member,is_active:event.target.checked})}/> {t("Account active")}</label>
          </div>
          <div className="staff-row-footer"><small>{t("Access:")} {member.permissions.map(permission=>t(permission)).join(", ")}</small><button type="button" className="button outline" disabled={busy} onClick={() => void saveMember(member)}>{t("Save staff profile")}</button></div>
        </article>)}</div>}
    </section>
    <p className="module-disclaimer">{t("All team members currently share the same staff-account authentication flow; role permissions control module APIs. Password reset and account recovery are not implemented.")}</p>
  </>;
}

export function SettingsModule() {
  const { t } = useLanguage();
  const [settings, setSettings] = useState<RestaurantSettings>({
    configured:false,name:"",address:"",phone:"",email:"",currency:"KZT",timezone:"Asia/Almaty",opening_hours:"",brand_start:"#173d37",brand_end:"#547f55",brand_accent:"#b97842",
  });
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    apiRequest<RestaurantSettings>("/settings")
      .then(setSettings)
      .catch((requestError: unknown) => setError(t(requestError instanceof Error ? requestError.message : "Could not load restaurant settings.")))
      .finally(() => setLoading(false));
  }, [t]);

  function setField<K extends keyof RestaurantSettings>(key:K,value:RestaurantSettings[K]) {
    setSettings((current) => ({...current,[key]:value}));
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(""); setNotice("");
    const {configured,...payload}=settings;
    try {
      const updated=await apiRequest<RestaurantSettings>("/settings",{method:"PUT",body:JSON.stringify(payload)});
      setSettings(updated); setNotice(t("Restaurant settings saved."));
      document.documentElement.style.setProperty("--brand-start",updated.brand_start);
      document.documentElement.style.setProperty("--brand-end",updated.brand_end);
      document.documentElement.style.setProperty("--brand-accent",updated.brand_accent);
    } catch (requestError) {
      setError(t(requestError instanceof Error ? requestError.message : "Could not save restaurant settings."));
    } finally { setBusy(false); }
  }

  return <>
    <SectionHeading eyebrow={t("RESTAURANT OPERATIONS / CONFIGURATION")} title={t("Restaurant settings")} description={t("Keep the business profile and operating details used by the team in one place.")}/>
    <ModuleMessage error={error} notice={notice}/>
    <section className="panel module-panel settings-panel">
      <div className="panel-head"><div><h3>{t("Business profile")}</h3><p>{t(settings.configured?"Saved restaurant details":"No restaurant profile has been saved yet.")}</p></div></div>
      {loading ? <p className="loading-line">{t("Loading settings…")}</p> :
        <form className="module-form settings-form" onSubmit={submit}>
          <label className="field-label">{t("Restaurant name")}<input value={settings.name} onChange={(event) => setField("name",event.target.value)} required maxLength={140}/></label>
          <div className="module-form-row"><label className="field-label">{t("Phone")}<input value={settings.phone} onChange={(event) => setField("phone",event.target.value)} maxLength={40}/></label><label className="field-label">{t("Contact email")}<input type="email" value={settings.email} onChange={(event) => setField("email",event.target.value)} maxLength={180}/></label></div>
          <label className="field-label">{t("Address")}<input value={settings.address} onChange={(event) => setField("address",event.target.value)} maxLength={240}/></label>
          <div className="module-form-row"><label className="field-label">{t("Currency")}<input value={settings.currency} onChange={(event) => setField("currency",event.target.value.toUpperCase())} required minLength={3} maxLength={3}/></label><label className="field-label">{t("Time zone")}<input value={settings.timezone} onChange={(event) => setField("timezone",event.target.value)} required maxLength={60} placeholder="Asia/Almaty"/></label></div>
          <label className="field-label">{t("Opening hours")}<textarea value={settings.opening_hours} onChange={(event) => setField("opening_hours",event.target.value)} rows={4} maxLength={2000} placeholder={t("Mon–Fri 12:00–23:00\nSat–Sun 10:00–00:00")}/></label>
          <div className="module-form-row"><label className="field-label">{t("Gradient start")}<input type="color" value={settings.brand_start} onChange={event=>setField("brand_start",event.target.value)}/></label><label className="field-label">{t("Gradient end")}<input type="color" value={settings.brand_end} onChange={event=>setField("brand_end",event.target.value)}/></label><label className="field-label">{t("Accent color")}<input type="color" value={settings.brand_accent} onChange={event=>setField("brand_accent",event.target.value)}/></label></div>
          <button type="submit" className="button dark" disabled={busy}>{busy?t("Saving…"):t("Save restaurant settings")}</button>
        </form>}
    </section>
  </>;
}
