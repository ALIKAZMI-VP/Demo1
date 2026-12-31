import { FormEvent, useEffect, useRef, useState } from "react";
import { api, blobUrl, newKey } from "../api";
import { Chat, ChatMessage, Customer, Session } from "../types";
import { can, Dialog, Empty, errorText, Notice, PageHead, useEvery, useLoad, WhatsAppLink } from "../ui";
import { CustomerPicker } from "./Appointments";
import { useDelayed } from "./Customers";

const TICKS: Record<string, string> = { queued: "Sending…", sent: "Sent", delivered: "Delivered", read: "Read", failed: "Not sent", skipped: "Not needed" };
const QUICK = ["Yes, that time is free. Shall I book it for you?", "Sorry, that time is taken. Which other time suits you?", "Please come 10 minutes early."];
const when = (at: string) => {
  const date = new Date(at);
  const time = date.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  return date.toDateString() === new Date().toDateString() ? time : `${date.toLocaleDateString("en-GB", { day: "numeric", month: "short" })}, ${time}`;
};

/** WhatsApp conversations. The address #messages/ID opens one of them. */
export function Messages({ session, onRead }: { session: Session; onRead: () => void }) {
  const [search, setSearch] = useState("");
  const text = useDelayed(search);
  const { data, error, reload } = useLoad(() => api<Chat[]>(`/whatsapp/chats?${new URLSearchParams({ search: text })}`), [text]);
  const openId = window.location.hash.split("/")[1] ?? "";
  useEvery(8, reload);
  return (
    <>
      <PageHead title="WhatsApp messages" note="Customers write to your salon's WhatsApp number. Answer them here." />
      <Notice>{error}</Notice>
      <div className={openId ? "inbox open" : "inbox"}>
        <section className="panel chats">
          <input type="search" aria-label="Search conversations" placeholder="Search by name" value={search} onChange={(event) => setSearch(event.target.value)} />
          {!data ? !error && <p className="muted" role="status">Loading…</p> : data.length === 0 ? <Empty title={text ? "Nothing found" : "No messages yet"}>{!text && (session.whatsapp ? "New messages appear here by themselves." : "The salon owner can connect WhatsApp under Settings.")}</Empty> : <ul>{data.map((chat) => (
            <li key={chat.id}><a href={`#messages/${chat.id}`} aria-current={chat.id === openId ? "true" : undefined}><strong>{chat.name}</strong>{chat.unread > 0 && <b className="badge">{chat.unread}<span className="hidden"> new</span></b>}<small className="clip">{chat.last_text}</small>{chat.last_message_at && <small>{when(chat.last_message_at)}</small>}</a></li>))}</ul>}
        </section>
        {openId ? <Conversation key={openId} id={openId} session={session} onChange={() => { void reload(); onRead(); }} /> : <section className="panel hint-pane"><Empty title="Choose a conversation" /></section>}
      </div>
    </>
  );
}

function Conversation({ id, session, onChange }: { id: string; session: Session; onChange: () => void }) {
  const { data, error, reload } = useLoad(async () => {
    const [chat, messages] = await Promise.all([api<Chat>(`/whatsapp/chats/${id}`), api<ChatMessage[]>(`/whatsapp/chats/${id}/messages`)]);
    return { chat, messages };
  }, [id]);
  const [older, setOlder] = useState<ChatMessage[]>([]);
  const [text, setText] = useState("");
  const [key, setKey] = useState(newKey);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const [linking, setLinking] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const last = data?.messages.at(-1)?.id;
  useEvery(5, reload);
  useEffect(() => { end.current?.scrollIntoView({ block: "nearest" }); }, [last]);
  useEffect(() => { if (data?.chat.unread) void api(`/whatsapp/chats/${id}/read`, "POST").then(onChange, () => {}); }, [id, data?.chat.unread]);

  async function send(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setProblem("");
    try {
      await api(`/whatsapp/chats/${id}/messages`, "POST", { text, key });
      setText("");
      setKey(newKey());
      await reload();
      onChange();
    } catch (failure) { setProblem(errorText(failure)); }
    setBusy(false);
  }
  async function earlier() {
    const first = older[0] ?? data?.messages[0];
    if (!first) return;
    try {
      const found = await api<ChatMessage[]>(`/whatsapp/chats/${id}/messages?${new URLSearchParams({ before: first.created_at })}`);
      setOlder([...found, ...older]);
      if (!found.length) setProblem("There are no earlier messages.");
    } catch (failure) { setProblem(errorText(failure)); }
  }
  if (!data) return <section className="panel conversation">{error ? <Notice>{error}</Notice> : <p className="muted" role="status">Loading…</p>}</section>;
  const { chat } = data;
  const shown = [...older.filter((item) => !data.messages.some((other) => other.id === item.id)), ...data.messages];
  return (
    <section className="panel conversation">
      <div className="panel-head"><div><a className="back" href="#messages">‹ All messages</a><h2>{chat.name}</h2>{chat.phone && <small>{chat.phone}</small>}</div>
        {can(session, "customers.manage") && !chat.customer_id && <button className="secondary" onClick={() => setLinking(true)}>Add to customers</button>}</div>
      <div className="thread" role="log" aria-label={`Messages with ${chat.name}`} tabIndex={0}>
        {data.messages.length >= 50 && <button className="link" onClick={earlier}>Show earlier messages</button>}
        {shown.length === 0 && <Empty title="No messages yet" />}
        {shown.map((item) => <div key={item.id} className={item.mine ? "bubble mine" : "bubble"}>
          {item.media_type && <Attachment item={item} />}
          <p className="keep-lines">{item.body}</p>
          <small>{when(item.created_at)}{item.mine && <> · <span className={item.status === "failed" ? "low" : ""}>{TICKS[item.status]}</span></>}{item.mine && item.kind !== "chat" && " · automatic"}</small>
          {item.error && item.status === "failed" && <small className="low">{item.error}</small>}
        </div>)}
        <div ref={end} />
      </div>
      {chat.opted_out && <Notice tone="info">This person wrote STOP, so automatic messages are off for them.</Notice>}
      <Notice>{problem || error}</Notice>
      {!session.whatsapp ? <Notice tone="info">WhatsApp is not connected, so you cannot answer from here.</Notice> : chat.can_write ? <form onSubmit={send}>
        <div className="options">{QUICK.map((line) => <button type="button" className="secondary" key={line} onClick={() => setText(line)}>{line}</button>)}</div>
        <div className="composer"><textarea required rows={2} maxLength={3500} aria-label="Your answer" placeholder="Write an answer" value={text} onChange={(event) => setText(event.target.value)} /><button disabled={busy || !text.trim()}>{busy ? "Sending…" : "Send"}</button></div>
      </form> : <Notice tone="info">WhatsApp allows answers from here only within 24 hours of the customer's last message. {chat.phone && <WhatsAppLink phone={chat.phone} text="">Write from your phone instead</WhatsAppLink>}</Notice>}
      {linking && <LinkCustomer chat={chat} onClose={() => setLinking(false)} onSaved={() => { setLinking(false); void reload(); onChange(); }} />}
    </section>
  );
}

function LinkCustomer({ chat, onClose, onSaved }: { chat: Chat; onClose: () => void; onSaved: () => void }) {
  const [problem, setProblem] = useState("");
  const choose = (customer: Customer | null) => { if (customer) api(`/whatsapp/chats/${chat.id}/customer`, "PUT", { customer_id: customer.id }).then(onSaved, (failure) => setProblem(errorText(failure))); };
  return <Dialog title={`Who is ${chat.name}?`} onClose={onClose}><p className="muted">Choose an existing customer or add a new one.</p><CustomerPicker value={null} onChange={choose} fresh={{ name: chat.name.startsWith("+") ? "" : chat.name, phone: chat.phone ?? "" }} /><Notice>{problem}</Notice></Dialog>;
}

/** Files are fetched only when someone opens them. */
function Attachment({ item }: { item: ChatMessage }) {
  const [url, setUrl] = useState("");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => () => { if (url) URL.revokeObjectURL(url); }, [url]);
  const kind = item.media_type!.split("/")[0];
  async function open() {
    setBusy(true);
    setProblem("");
    try {
      const file = await blobUrl(`/whatsapp/messages/${item.id}/media`);
      if (["image", "audio", "video"].includes(kind)) setUrl(file);
      else { Object.assign(document.createElement("a"), { href: file, download: "whatsapp-file" }).click(); setTimeout(() => URL.revokeObjectURL(file), 1000); }
    } catch (failure) { setProblem(errorText(failure)); }
    setBusy(false);
  }
  if (url) return kind === "image" ? <img src={url} alt="Sent by the customer" /> : kind === "audio" ? <audio controls src={url} /> : <video controls src={url} />;
  return <><button className="secondary" disabled={busy} onClick={open}>{busy ? "Opening…" : kind === "image" ? "Show photo" : kind === "audio" ? "Play voice message" : kind === "video" ? "Play video" : "Download file"}</button><Notice>{problem}</Notice></>;
}
