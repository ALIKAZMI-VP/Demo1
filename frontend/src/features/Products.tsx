import { useState } from "react";
import { api } from "../api";
import { Branch, Product, Session, TaxRate } from "../types";
import { can, Dialog, Empty, money, moneyStep, Notice, PageHead, SaveForm, Status, TaxSelect, useLoad } from "../ui";

const REASONS: Record<string, string> = { received: "New stock received", used: "Used in the salon", damaged: "Damaged or expired", returned: "Returned by a customer", correction: "Correct the count", sale: "Sold", void: "Invoice voided" };
const inStock = (product: Product, branchId: string) => product.stock.find((item) => item.branch_id === branchId)?.quantity ?? 0;

export function Products({ session, branches }: { session: Session; branches: Branch[] }) {
  const { data, error, reload } = useLoad(async () => {
    const [products, rates] = await Promise.all([api<Product[]>("/products"), api<TaxRate[]>("/tax-rates")]);
    return { products, rates };
  }, []);
  const [editing, setEditing] = useState<Product | "new" | null>(null);
  const [stocking, setStocking] = useState<Product | null>(null);
  const manage = can(session, "catalog.manage");
  const active = branches.filter((branch) => branch.active);
  return (
    <>
      <PageHead title="Products" note="What you sell or use, and how many you have.">
        {manage && <button disabled={!data} onClick={() => setEditing("new")}>Add product</button>}
      </PageHead>
      <Notice>{error}</Notice>
      <section className="panel">
        {!data ? !error && <p className="muted" role="status">Loading…</p> : data.products.length === 0 ? <Empty title="No products yet">Add one, for example a shampoo you sell.</Empty> : (
          <div className="table-wrap"><table>
            <thead><tr><th>Product</th><th>Category</th><th className="number">Price</th>{active.map((branch) => <th className="number" key={branch.id}>{active.length > 1 ? branch.name : "In stock"}</th>)}<th /></tr></thead>
            <tbody>{data.products.map((item) => (
              <tr key={item.id}>
                <td>{item.name} {!item.active && <Status value="inactive" />}<small>{item.sku}</small></td><td>{item.category ?? "–"}</td>
                <td className="number">{money(item.price, session.currency_code)}</td>
                {active.map((branch) => { const count = inStock(item, branch.id); return <td className="number" key={branch.id}>{count}{item.active && count <= item.low_stock_at && <small className="low">Low</small>}</td>; })}
                <td className="number">{manage && <><button className="link" aria-label={`Change stock of ${item.name}`} disabled={!active.length} onClick={() => setStocking(item)}>Stock</button> <button className="link" aria-label={`Edit ${item.name}`} onClick={() => setEditing(item)}>Edit</button></>}</td>
              </tr>))}
            </tbody>
          </table></div>
        )}
      </section>
      {editing && data && <ProductForm session={session} rates={data.rates} product={editing === "new" ? null : editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); void reload(); }} />}
      {stocking && <StockForm product={stocking} branches={active} onClose={() => setStocking(null)} onSaved={() => { setStocking(null); void reload(); }} />}
    </>
  );
}

function ProductForm({ session, rates, product, onClose, onSaved }: { session: Session; rates: TaxRate[]; product: Product | null; onClose: () => void; onSaved: () => void }) {
  const [form, setForm] = useState({
    name: product?.name ?? "", category: product?.category ?? "", sku: product?.sku ?? "", tax_rate_id: product?.tax_rate_id ?? "",
    price: product ? Number(product.price).toFixed(session.currency_decimals) : "", low_stock_at: String(product?.low_stock_at ?? 2), active: product?.active ?? true,
  });
  const set = (change: Partial<typeof form>) => setForm({ ...form, ...change });
  return (
    <Dialog title={product ? "Edit product" : "Add product"} onClose={onClose}>
      <SaveForm onCancel={onClose} onDone={onSaved} onSave={() => api(product ? `/products/${product.id}` : "/products", product ? "PUT" : "POST", { ...form, tax_rate_id: form.tax_rate_id || null, low_stock_at: Number(form.low_stock_at) })}>
        <label>Name<input required minLength={2} value={form.name} onChange={(e) => set({ name: e.target.value })} /></label>
        <div className="columns">
          <label>Category<input value={form.category} onChange={(e) => set({ category: e.target.value })} /></label>
          <label>Product code<input value={form.sku} onChange={(e) => set({ sku: e.target.value })} /></label>
          <label>Price ({session.currency_code})<input required type="number" min={0} step={moneyStep(session)} value={form.price} onChange={(e) => set({ price: e.target.value })} /></label>
          <TaxSelect value={form.tax_rate_id} rates={rates} onChange={(tax_rate_id) => set({ tax_rate_id })} />
        </div>
        <label>Warn when stock is at or below<input required type="number" min={0} value={form.low_stock_at} onChange={(e) => set({ low_stock_at: e.target.value })} /></label>
        <label className="check"><input type="checkbox" checked={form.active} onChange={(e) => set({ active: e.target.checked })} />Can be sold</label>
        {!product && <p className="muted">After saving, use Stock to enter how many you have.</p>}
      </SaveForm>
    </Dialog>
  );
}

type Movement = { id: string; local_time: string; branch_name: string; change: number; balance: number; reason: string; note: string | null };

function StockForm({ product, branches, onClose, onSaved }: { product: Product; branches: Branch[]; onClose: () => void; onSaved: () => void }) {
  const [branchId, setBranchId] = useState(branches[0].id);
  const [reason, setReason] = useState("received");
  const [quantity, setQuantity] = useState("");
  const [note, setNote] = useState("");
  const history = useLoad(() => api<Movement[]>(`/products/${product.id}/movements`), [product.id]);
  const now = inStock(product, branchId);
  const change = reason === "correction" ? Number(quantity) - now : (reason === "received" || reason === "returned" ? 1 : -1) * Number(quantity);
  return (
    <Dialog title={`Stock of ${product.name}`} onClose={onClose}>
      <SaveForm disabled={!quantity || !change} onCancel={onClose} onDone={onSaved} onSave={() => api(`/products/${product.id}/stock`, "POST", { branch_id: branchId, change, reason, note })}>
        {branches.length > 1 && <label>Branch<select value={branchId} onChange={(e) => setBranchId(e.target.value)}>{branches.map((branch) => <option key={branch.id} value={branch.id}>{branch.name}</option>)}</select></label>}
        <div className="columns">
          <label>What happened<select value={reason} onChange={(e) => setReason(e.target.value)}>{["received", "used", "damaged", "returned", "correction"].map((key) => <option key={key} value={key}>{REASONS[key]}</option>)}</select></label>
          <label>{reason === "correction" ? "Actual number in stock" : "How many"}<input required type="number" min={reason === "correction" ? 0 : 1} max={100000} value={quantity} onChange={(e) => setQuantity(e.target.value)} /></label>
        </div>
        <label>Note<input maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} /></label>
        <p className="muted">Now {now}{quantity && ` → ${now + change}`}</p>
      </SaveForm>
      <Notice>{history.error}</Notice>
      {history.data && history.data.length > 0 && <><h2 className="spaced">History</h2><ul className="history">{history.data.map((item) => (
        <li key={item.id}><strong>{item.change > 0 ? "+" : ""}{item.change}</strong> {REASONS[item.reason]} → {item.balance} left<small>{item.local_time.replace("T", " ")} · {item.branch_name}{item.note && ` · ${item.note}`}</small></li>))}</ul></>}
    </Dialog>
  );
}
