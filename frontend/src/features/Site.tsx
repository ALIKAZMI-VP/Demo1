import { createContext, ReactNode, useContext, useEffect, useState } from "react";
import { customerApi, customerSignOut, resumeCustomer } from "../api";
import { Account } from "../types";
import { APP } from "../brand";
import { errorText, Notice } from "../ui";

type Customer = { account: Account | null; ready: boolean; reload: () => Promise<void>; signOut: () => Promise<void> };
const CustomerContext = createContext<Customer>({ account: null, ready: false, reload: async () => {}, signOut: async () => {} });
export const useCustomer = () => useContext(CustomerContext);

/** Frame for every page customers and visitors open. Knows who is signed in. */
export function Site({ children }: { children: ReactNode }) {
  const [account, setAccount] = useState<Account | null>(null);
  const [ready, setReady] = useState(false);
  const [problem, setProblem] = useState("");
  const reload = async () => setAccount(await customerApi<Account>("/account"));
  const signOut = async () => { await customerSignOut(); setAccount(null); };
  useEffect(() => {
    resumeCustomer().then((signedIn) => (signedIn ? reload() : undefined)).catch((error) => setProblem(errorText(error))).finally(() => setReady(true));
  }, []);
  return (
    <CustomerContext.Provider value={{ account, ready, reload, signOut }}>
      <div className="site-bar"><a className="brand" href="/find">{APP}</a>
        <nav aria-label="Main"><a href="/find">Find a salon</a><a href="/account">{account ? "My appointments" : "Sign in"}</a>{!account && <a href="/">For salons</a>}</nav></div>
      <Notice>{problem}</Notice>
      {children}
    </CustomerContext.Provider>
  );
}

export function Frame({ title, note, wide = false, children }: { title: string; note?: ReactNode; wide?: boolean; children: ReactNode }) {
  useEffect(() => { document.title = `${title} · ${APP}`; }, [title]);
  return <main className={wide ? "public wide" : "public"}><header><h1>{title}</h1>{note && <p className="muted">{note}</p>}</header>{children}</main>;
}
