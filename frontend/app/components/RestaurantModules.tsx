"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { apiRequest } from "../lib/api";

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
};

const money = (value: number) => new Intl.NumberFormat("en-US", {
  style: "currency", currency: "KZT", maximumFractionDigits: 0,
}).format(value).replace("KZT", "₸");
const unitCostLabel = (value: number | null) => value === null
  ? "Not set"
  : `${new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 }).format(value)} ₸`;
const today = () => new Date().toISOString().slice(0, 10);
const firstOfMonth = () => `${today().slice(0, 7)}-01`;

function SectionHeading({ eyebrow, title, description }: { eyebrow: string; title: string; description: string }) {
  return <div className="page-heading"><div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{description}</p></div></div>;
}

function ModuleMessage({ error, notice }: { error: string; notice: string }) {
  return <>{error && <div className="error-banner" role="alert">{error}</div>}{notice && <div className="notice" role="status">{notice}</div>}</>;
}

export function InventoryModule() {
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
      setError(requestError instanceof Error ? requestError.message : "Could not load inventory.");
    } finally {
      setLoading(false);
    }
  }, []);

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
        setNotice("Inventory item added with an opening stock record.");
      } else {
        await apiRequest<InventoryItem>(`/inventory/${editingId}`, {
          method: "PUT",
          body: JSON.stringify({
            name, unit, low_stock_threshold: Number(threshold),
            is_active: true,
            unit_cost: unitCost.trim() ? Number(unitCost) : null,
          }),
        });
        setNotice("Inventory item updated.");
      }
      setEditingId(null); setName(""); setUnit("kg"); setThreshold("1"); setStartingQuantity("0"); setUnitCost("");
      await refresh();
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not save the inventory item.");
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
      setDelta(""); setReason(""); setNotice("Stock movement recorded.");
      await refresh();
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not record the stock movement.");
    } finally {
      setBusy(false);
    }
  }

  async function archiveItem(item: InventoryItem) {
    if (!window.confirm(`Archive ${item.name}? Movement history will be retained.`)) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await apiRequest<void>(`/inventory/${item.id}`, { method: "DELETE" });
      setNotice("Inventory item archived; its movement history is retained.");
      await refresh();
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not archive the item.");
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
    <SectionHeading eyebrow="RESTAURANT OPERATIONS / STOCK" title="Inventory" description="Track ingredient quantities, receive stock, and review every adjustment."/>
    <ModuleMessage error={error} notice={notice}/>
    <div className="module-metrics">
      <article className="metric-card"><span>Active ingredients</span><strong>{items.length}</strong><small>Current inventory list</small></article>
      <article className="metric-card"><span>Low-stock alerts</span><strong>{items.filter((item) => item.low_stock).length}</strong><small>At or below reorder threshold</small></article>
      <article className="metric-card"><span>Recent movements</span><strong>{movements.length}</strong><small>Most recent 30 records</small></article>
    </div>
    <div className="module-grid">
      <section className="panel module-panel">
        <div className="panel-head"><div><h3>{editingId === null ? "Add an ingredient" : "Edit ingredient"}</h3><p>Quantities change only through recorded stock movements.</p></div></div>
        <form className="module-form" onSubmit={submitItem}>
          <label className="field-label">Ingredient name<input value={name} onChange={(event) => setName(event.target.value)} required maxLength={140}/></label>
          <div className="module-form-row">
            <label className="field-label">Unit<input value={unit} onChange={(event) => setUnit(event.target.value)} required maxLength={30} placeholder="kg, L, pcs"/></label>
            <label className="field-label">Low-stock threshold<input type="number" value={threshold} onChange={(event) => setThreshold(event.target.value)} min="0" step="any" required/></label>
          </div>
          <label className="field-label">Current unit cost (₸ per unit)<input type="number" value={unitCost} onChange={(event) => setUnitCost(event.target.value)} min="0" step="any" placeholder="Optional; used for current recipe estimates"/></label>
          {editingId === null && <label className="field-label">Opening quantity<input type="number" value={startingQuantity} onChange={(event) => setStartingQuantity(event.target.value)} min="0" step="any" required/></label>}
          <div className="module-actions">
            <button type="submit" className="button dark" disabled={busy}>{busy ? "Saving…" : editingId === null ? "Add ingredient" : "Save ingredient"}</button>
            {editingId !== null && <button type="button" className="button outline" onClick={() => {setEditingId(null);setName("");setUnit("kg");setThreshold("1");setUnitCost("");}}>Cancel</button>}
          </div>
        </form>
      </section>
      <section className="panel module-panel">
        <div className="panel-head"><div><h3>Record stock movement</h3><p>Use a positive quantity for stock-in or negative for usage/waste.</p></div></div>
        <form className="module-form" onSubmit={addMovement}>
          <label className="field-label">Ingredient<select value={selectedId ?? ""} onChange={(event) => setSelectedId(event.target.value ? Number(event.target.value) : null)} required>
            <option value="">Choose an ingredient</option>{items.map((item) => <option value={item.id} key={item.id}>{item.name} · {item.quantity} {item.unit}</option>)}
          </select></label>
          <div className="module-form-row">
            <label className="field-label">Quantity change<input type="number" value={delta} onChange={(event) => setDelta(event.target.value)} step="any" required placeholder="+5 or -1"/></label>
            <label className="field-label">Reason<input value={reason} onChange={(event) => setReason(event.target.value)} required maxLength={240} placeholder="Delivery, prep, waste…"/></label>
          </div>
          <button type="submit" className="button dark" disabled={busy || selectedId === null}>Record movement</button>
        </form>
      </section>
    </div>
    <section className="panel module-panel">
      <div className="panel-head"><div><h3>Current stock</h3><p>Low-stock indicators use the thresholds saved per item.</p></div><span className="tiny-badge">{items.length} ITEMS</span></div>
      {loading ? <p className="loading-line">Loading inventory…</p> : items.length === 0 ? <p className="empty-cell">No inventory items yet. Add the first ingredient above.</p> :
        <div className="table-scroll"><table><thead><tr><th>INGREDIENT</th><th>ON HAND</th><th>REORDER AT</th><th>UNIT COST</th><th>STATUS</th><th>ACTIONS</th></tr></thead><tbody>
          {items.map((item) => <tr key={item.id}><td>{item.name}</td><td>{item.quantity} {item.unit}</td><td>{item.low_stock_threshold} {item.unit}</td><td>{unitCostLabel(item.unit_cost)} / {item.unit}</td><td><span className={`availability-pill ${item.low_stock ? "off" : "on"}`}>{item.low_stock ? "Low stock" : "In stock"}</span></td><td><div className="table-actions"><button type="button" className="text-button" onClick={() => editItem(item)}>Edit</button><button type="button" className="text-button archive-action" disabled={busy} onClick={() => void archiveItem(item)}>Archive</button></div></td></tr>)}
        </tbody></table></div>}
    </section>
    <section className="panel module-panel">
      <div className="panel-head"><div><h3>Stock movement history</h3><p>Opening balances, deliveries, usage, and adjustments.</p></div></div>
      {movements.length === 0 ? <p className="empty-cell">Movements will appear after stock is recorded.</p> :
        <div className="movement-list">{movements.map((movement) => <div className="movement-row" key={movement.id}>
          <div><b>{itemNames.get(movement.item_id) ?? `Item #${movement.item_id}`}</b><small>{movement.reason} · {new Date(movement.created_at).toLocaleString()}</small></div>
          <strong className={movement.delta < 0 ? "movement-negative" : "movement-positive"}>{movement.delta > 0 ? "+" : ""}{movement.delta}</strong>
        </div>)}</div>}
    </section>
  </>;
}

export function FinanceModule() {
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
      setError(requestError instanceof Error ? requestError.message : "Could not load the finance report.");
    } finally {
      setLoading(false);
    }
  }, [startDate, endDate]);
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
      setNotice(editingId === null ? "Expense recorded." : "Expense updated.");
      resetForm(); await refresh();
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not save the expense.");
    } finally { setBusy(false); }
  }
  async function voidExpense(expense: Expense) {
    if (!window.confirm(`Void the ${money(expense.amount)} ${expense.category} expense? The audit record will be retained.`)) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await apiRequest<void>(`/expenses/${expense.id}`, {method:"DELETE"});
      setNotice("Expense voided; the audit record was retained."); await refresh();
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not void the expense.");
    } finally { setBusy(false); }
  }

  return <>
    <SectionHeading eyebrow="RESTAURANT OPERATIONS / FINANCE" title="Finance & analytics" description="Review completed sales and recorded expenses. Results use only data entered in Gastro ai."/>
    <ModuleMessage error={error} notice={notice}/>
    <div className="report-toolbar"><div><b>Reporting period</b><small>Completed orders and non-void expenses</small></div><div className="date-range"><label>From<input type="date" value={startDate} onChange={(event) => setStartDate(event.target.value)}/></label><label>To<input type="date" value={endDate} onChange={(event) => setEndDate(event.target.value)}/></label></div></div>
    <div className="module-metrics finance-metrics">
      <article className="metric-card"><span>Recorded revenue</span><strong>{money(summary?.revenue ?? 0)}</strong><small>Completed orders only</small></article>
      <article className="metric-card"><span>Recorded expenses</span><strong>{money(summary?.expenses ?? 0)}</strong><small>Non-void expense entries</small></article>
      <article className="metric-card"><span>Profit before tax</span><strong>{money(summary?.profit_before_tax ?? 0)}</strong><small>Revenue less recorded expenses</small></article>
      <article className="metric-card"><span>Average completed order</span><strong>{money(summary?.average_completed_order ?? 0)}</strong><small>{summary?.completed_orders ?? 0} completed orders</small></article>
    </div>
    <div className="module-grid">
      <section className="panel module-panel">
        <div className="panel-head"><div><h3>{editingId === null ? "Record an expense" : "Edit expense"}</h3><p>Voiding preserves the audit trail.</p></div></div>
        <form className="module-form" onSubmit={submitExpense}>
          <label className="field-label">Category<input value={category} onChange={(event) => setCategory(event.target.value)} required maxLength={80} placeholder="Food supplies, rent, utilities"/></label>
          <div className="module-form-row"><label className="field-label">Amount (₸)<input type="number" value={amount} onChange={(event) => setAmount(event.target.value)} min="0.01" step="any" required/></label><label className="field-label">Date<input type="date" value={incurredOn} onChange={(event) => setIncurredOn(event.target.value)} required/></label></div>
          <label className="field-label">Notes<textarea value={notes} onChange={(event) => setNotes(event.target.value)} rows={3} maxLength={2000}/></label>
          <div className="module-actions"><button type="submit" className="button dark" disabled={busy}>{busy?"Saving…":editingId===null?"Add expense":"Save expense"}</button>{editingId!==null&&<button type="button" className="button outline" onClick={resetForm}>Cancel</button>}</div>
        </form>
      </section>
      <section className="panel module-panel">
        <div className="panel-head"><div><h3>Expense ledger</h3><p>{startDate} to {endDate}</p></div><span className="tiny-badge">{summary?.expense_items.length ?? 0} RECORDS</span></div>
        {loading ? <p className="loading-line">Loading finance data…</p> : !summary?.expense_items.length ? <p className="empty-cell">No expenses recorded in this period.</p> :
          <div className="expense-list">{summary.expense_items.map((expense) => <article className="expense-row" key={expense.id}>
            <div><b>{expense.category}</b><small>{expense.incurred_on}{expense.notes ? ` · ${expense.notes}` : ""}</small></div><strong>{money(expense.amount)}</strong>
            <div className="table-actions"><button type="button" className="text-button" onClick={() => editExpense(expense)}>Edit</button><button type="button" className="text-button archive-action" disabled={busy} onClick={() => void voidExpense(expense)}>Void</button></div>
          </article>)}</div>}
      </section>
    </div>
    <p className="module-disclaimer">Finance totals exclude unrecorded costs, refunds, tax, payroll, payment fees, and inventory valuation. They are operational summaries, not accounting statements.</p>
  </>;
}

const STAFF_ROLES: StaffMember["staff_role"][] = ["manager","chef","server","cashier"];
export function StaffModule({ accountId }: { accountId: number }) {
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
    catch (requestError) { setError(requestError instanceof Error ? requestError.message : "Could not load staff."); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { void refresh(); }, [refresh]);

  async function createStaff(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(""); setNotice("");
    try {
      await apiRequest<StaffMember>("/staff", {
        method:"POST", body:JSON.stringify({full_name:fullName,email,password,job_title:jobTitle,staff_role:staffRole}),
      });
      setFullName(""); setEmail(""); setPassword(""); setJobTitle("");
      setNotice("Staff account created. Share the temporary password securely."); await refresh();
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not create the staff account.");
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
      setNotice(`${updated.full_name}'s staff profile was saved.`);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not save the staff profile.");
    } finally { setBusy(false); }
  }

  return <>
    <SectionHeading eyebrow="RESTAURANT OPERATIONS / TEAM" title="Staff administration" description="Manage staff access, job roles, and the permissions attached to each role."/>
    <ModuleMessage error={error} notice={notice}/>
    <div className="module-grid staff-grid">
      <section className="panel module-panel">
        <div className="panel-head"><div><h3>Add a staff member</h3><p>New accounts must use a unique email and a 12-character password.</p></div></div>
        <form className="module-form" onSubmit={createStaff}>
          <label className="field-label">Full name<input value={fullName} onChange={(event) => setFullName(event.target.value)} required maxLength={120}/></label>
          <label className="field-label">Email<input type="email" value={email} onChange={(event) => setEmail(event.target.value)} required maxLength={180}/></label>
          <label className="field-label">Temporary password<input type="password" value={password} onChange={(event) => setPassword(event.target.value)} required minLength={12} maxLength={128} autoComplete="new-password"/></label>
          <div className="module-form-row"><label className="field-label">Job title<input value={jobTitle} onChange={(event) => setJobTitle(event.target.value)} maxLength={80} placeholder="Head chef"/></label>
            <label className="field-label">Role<select value={staffRole} onChange={(event) => setStaffRole(event.target.value as StaffMember["staff_role"])}>{STAFF_ROLES.map((role) => <option key={role} value={role}>{role[0].toUpperCase()+role.slice(1)}</option>)}</select></label></div>
          <button type="submit" className="button dark" disabled={busy}>{busy?"Creating…":"Create staff account"}</button>
        </form>
      </section>
      <section className="panel module-panel">
        <div className="panel-head"><div><h3>Role permissions</h3><p>Permissions are enforced by the backend on each management API.</p></div></div>
        <div className="permission-list">
          {STAFF_ROLES.map((role) => <div className="permission-row" key={role}><b>{role}</b><span>{role==="manager"?"All modules":role==="chef"?"Menu, inventory":role==="server"?"Orders, customer profiles":"Orders, finance"}</span></div>)}
          <p>Legacy staff accounts without a profile retain manager access until assigned a role.</p>
        </div>
      </section>
    </div>
    <section className="panel module-panel">
      <div className="panel-head"><div><h3>Team directory</h3><p>{members.length} staff accounts</p></div><span className="tiny-badge">{members.filter((member) => member.is_active).length} ACTIVE</span></div>
      {loading ? <p className="loading-line">Loading staff…</p> : members.length === 0 ? <p className="empty-cell">No staff accounts found.</p> :
        <div className="staff-list">{members.map((member) => <article className="staff-row" key={member.account_id}>
          <div className="staff-row-heading"><div><b>{member.full_name}</b><small>{member.email}{member.account_id===accountId?" · You":""}</small></div><span className={`availability-pill ${member.is_active?"on":"off"}`}>{member.is_active?"Active":"Disabled"}</span></div>
          <div className="staff-edit-grid">
            <label className="field-label">Name<input value={member.full_name} onChange={(event) => changeMember({...member,full_name:event.target.value})} maxLength={120}/></label>
            <label className="field-label">Job title<input value={member.job_title} onChange={(event) => changeMember({...member,job_title:event.target.value})} maxLength={80}/></label>
            <label className="field-label">Role<select value={member.staff_role} onChange={(event) => changeMember({...member,staff_role:event.target.value as StaffMember["staff_role"]})}>{STAFF_ROLES.map((role) => <option value={role} key={role}>{role}</option>)}</select></label>
            <label className="menu-check"><input type="checkbox" checked={member.is_active} onChange={(event) => changeMember({...member,is_active:event.target.checked})}/> Account active</label>
          </div>
          <div className="staff-row-footer"><small>Access: {member.permissions.join(", ")}</small><button type="button" className="button outline" disabled={busy} onClick={() => void saveMember(member)}>Save staff profile</button></div>
        </article>)}</div>}
    </section>
    <p className="module-disclaimer">All team members currently share the same staff-account authentication flow; role permissions control module APIs. Password reset and account recovery are not implemented.</p>
  </>;
}

export function SettingsModule() {
  const [settings, setSettings] = useState<RestaurantSettings>({
    configured:false,name:"",address:"",phone:"",email:"",currency:"KZT",timezone:"Asia/Almaty",opening_hours:"",
  });
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    apiRequest<RestaurantSettings>("/settings")
      .then(setSettings)
      .catch((requestError: unknown) => setError(requestError instanceof Error ? requestError.message : "Could not load restaurant settings."))
      .finally(() => setLoading(false));
  }, []);

  function setField<K extends keyof RestaurantSettings>(key:K,value:RestaurantSettings[K]) {
    setSettings((current) => ({...current,[key]:value}));
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(""); setNotice("");
    const {configured,...payload}=settings;
    try {
      const updated=await apiRequest<RestaurantSettings>("/settings",{method:"PUT",body:JSON.stringify(payload)});
      setSettings(updated); setNotice("Restaurant settings saved.");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not save restaurant settings.");
    } finally { setBusy(false); }
  }

  return <>
    <SectionHeading eyebrow="RESTAURANT OPERATIONS / CONFIGURATION" title="Restaurant settings" description="Keep the business profile and operating details used by the team in one place."/>
    <ModuleMessage error={error} notice={notice}/>
    <section className="panel module-panel settings-panel">
      <div className="panel-head"><div><h3>Business profile</h3><p>{settings.configured?"Saved restaurant details":"No restaurant profile has been saved yet."}</p></div></div>
      {loading ? <p className="loading-line">Loading settings…</p> :
        <form className="module-form settings-form" onSubmit={submit}>
          <label className="field-label">Restaurant name<input value={settings.name} onChange={(event) => setField("name",event.target.value)} required maxLength={140}/></label>
          <div className="module-form-row"><label className="field-label">Phone<input value={settings.phone} onChange={(event) => setField("phone",event.target.value)} maxLength={40}/></label><label className="field-label">Contact email<input type="email" value={settings.email} onChange={(event) => setField("email",event.target.value)} maxLength={180}/></label></div>
          <label className="field-label">Address<input value={settings.address} onChange={(event) => setField("address",event.target.value)} maxLength={240}/></label>
          <div className="module-form-row"><label className="field-label">Currency<input value={settings.currency} onChange={(event) => setField("currency",event.target.value.toUpperCase())} required minLength={3} maxLength={3}/></label><label className="field-label">Time zone<input value={settings.timezone} onChange={(event) => setField("timezone",event.target.value)} required maxLength={60} placeholder="Asia/Almaty"/></label></div>
          <label className="field-label">Opening hours<textarea value={settings.opening_hours} onChange={(event) => setField("opening_hours",event.target.value)} rows={4} maxLength={2000} placeholder={"Mon–Fri 12:00–23:00\nSat–Sun 10:00–00:00"}/></label>
          <button type="submit" className="button dark" disabled={busy}>{busy?"Saving…":"Save restaurant settings"}</button>
        </form>}
    </section>
  </>;
}
