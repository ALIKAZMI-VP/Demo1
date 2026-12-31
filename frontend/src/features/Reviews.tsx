import { useState } from "react";
import { api } from "../api";
import { Review, Session } from "../types";
import { can, Dialog, Empty, Notice, PageHead, SaveForm, Stars, useLoad } from "../ui";

const PAGE_SIZE = 25;

export function Reviews({ session }: { session: Session }) {
  const [offset, setOffset] = useState(0);
  const { data, error, reload } = useLoad(() => api<{ total: number; average: number | null; items: Review[] }>(`/reviews?limit=${PAGE_SIZE}&offset=${offset}`), [offset]);
  const [answering, setAnswering] = useState<Review | null>(null);
  return (
    <>
      <PageHead title="Reviews" note={data && <Stars value={data.average} count={data.total} />} />
      <Notice>{error}</Notice>
      <section className="panel">
        {!data ? !error && <p className="muted" role="status">Loading…</p> : data.items.length === 0 ? <Empty title="No reviews yet">Customers can rate a visit after you complete their appointment.</Empty> : <ul className="history lines">{data.items.map((item) => (
          <li key={item.id}><div><Stars value={item.rating} /> <strong>{item.customer_name}</strong><small>{item.branch_name} · {item.day} · shown as “{item.author}”</small>{item.comment && <p className="keep-lines">{item.comment}</p>}{item.reply && <p className="note"><strong>Your answer:</strong> {item.reply}</p>}</div>
            {can(session, "catalog.manage") && <button className="link" aria-label={`Answer ${item.customer_name}`} onClick={() => setAnswering(item)}>{item.reply ? "Edit answer" : "Answer"}</button>}</li>))}</ul>}
        {data && data.total > PAGE_SIZE && <div className="pager"><button className="secondary" disabled={!offset} onClick={() => setOffset(offset - PAGE_SIZE)}>Previous</button><span>{offset + 1}–{Math.min(offset + PAGE_SIZE, data.total)} of {data.total}</span><button className="secondary" disabled={offset + PAGE_SIZE >= data.total} onClick={() => setOffset(offset + PAGE_SIZE)}>Next</button></div>}
      </section>
      {answering && <Answer review={answering} onClose={() => setAnswering(null)} onSaved={() => { setAnswering(null); void reload(); }} />}
    </>
  );
}

function Answer({ review, onClose, onSaved }: { review: Review; onClose: () => void; onSaved: () => void }) {
  const [reply, setReply] = useState(review.reply ?? "");
  return (
    <Dialog title={`Answer ${review.customer_name}`} onClose={onClose}>
      <SaveForm onCancel={onClose} onDone={onSaved} onSave={() => api(`/reviews/${review.id}/reply`, "PUT", { reply })}>
        {review.comment && <p className="note">{review.comment}</p>}
        <label>Your answer, shown in public<textarea rows={4} maxLength={1000} value={reply} onChange={(e) => setReply(e.target.value)} /></label>
        <p className="muted">Do not mention private details of the visit. Leave empty to remove your answer.</p>
      </SaveForm>
    </Dialog>
  );
}
