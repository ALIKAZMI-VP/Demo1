import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import { AccountPage } from "./features/Account";
import { Boundary } from "./features/Boundary";
import { FindPage } from "./features/Find";
import { BookingPage, ManagePage } from "./features/Online";
import { ForgotPage, OwnerSignupPage, ResetPage, VerifyPage } from "./features/Recovery";
import { SalonPublicPage } from "./features/SalonPage";
import { Site } from "./features/Site";
import "./styles.css";

// These pages are for customers and visitors. Everything else is the salon workspace.
const [, page, value = ""] = window.location.pathname.split("/").map((part, index) => (index === 1 && window.location.pathname.startsWith("/login/customer") ? "account" : part));
const pages: Record<string, () => JSX.Element> = {
  find: () => <FindPage />, account: () => <AccountPage />, forgot: () => <ForgotPage />, reset: () => <ResetPage />, verify: () => <VerifyPage />, signup: () => <OwnerSignupPage />,
  ...(value ? { salon: () => <SalonPublicPage slug={decodeURIComponent(value)} />, book: () => <BookingPage slug={decodeURIComponent(value)} />, manage: () => <ManagePage token={value} /> } : {}),
};
const content = pages[page] ? <Site>{pages[page]()}</Site> : <App />;

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <Boundary>{content}</Boundary>
  </React.StrictMode>,
);
