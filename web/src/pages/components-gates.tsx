// The component overview's part for what stands in front of the pages (pages/components.tsx): the registration card
// (DESIGN.md §6.6) and, on the dashboard at a web address, the account: the password field with its eye, the login page,
// its sign-up (in the registration card's form, or its own short one), the top bar's "Log out" (§6.7) and Settings'
// "Your account" (§6.5). The samples say what the server says (agentcake/data/api.en.json): a password the rules
// refuse, an incorrect email address or password, logging in closed, and how to set a new password on the server.
import { AccountCard } from "@/components/cake/account-card"
import { LogOutButton } from "@/components/cake/app-shell"
import { LoginCard } from "@/components/cake/login-card"
import { RegisterCard } from "@/components/cake/register-card"
import { Label } from "@/components/ui/label"
import { PasswordInput } from "@/components/ui/password-input"
import type { Registration } from "@/data/types"
import { PRODUCT_NAME } from "@/lib/product"
import { Block } from "@/pages/component-block"
import { nothing } from "@/pages/component-samples"

const INCORRECT = "Incorrect email address or password."
const SHORT = "The password must have at least 15 characters."
const COMMANDS = "With Docker Compose, run docker compose exec agentcake python3 -I -m agentcake dashboard password in the release folder. With systemd, run sudo -u cake env CAKE_HOME=/var/lib/cake python3 -I /opt/cake/app/agentcake/__main__.py dashboard password."
const RESET = `Forgot your password, or didn't set up this account yourself? Set a new password on the server. The command also asks for the email address. ${COMMANDS} A new password logs out everyone who's logged in.`
const CLOSED = `Logging in is off after 100 failed login attempts in a row. To turn it back on, set the password again on the server. ${COMMANDS}`
const NOT_SENT = `${PRODUCT_NAME} couldn't reach tartini.ai ([Errno 8] nodename nor servname provided, or not known). Check your internet connection, and then try again.`
const OWNER = { email: "owner@example.com", company: "Example Shop" }

export function GateBlocks({ registration }: { registration: Registration }) {
  return (
    <>
      <Block name="RegisterCard" use={[
          `The registration card appears before every page until this ${PRODUCT_NAME} is registered. Select View registration data to see the exact JSON that the button sends. The button stays disabled until the email address is valid.`,
          `In this example, the registration couldn't be sent, so the card shows the reason and a Continue button. ${PRODUCT_NAME} doesn't retry, and the card appears again the next time you open it.`,
        ]} code="src/lib/registration.ts">
        <div className="w-full">
          <RegisterCard rules={registration} outcome={{ state: "not_sent", message: NOT_SENT }} onRegister={nothing} onContinue={nothing} initial={OWNER} />
        </div>
      </Block>
      <Block name="PasswordInput" use={[
          "Every password field on the dashboard at a web address has an eye button. Select it to show the password, and select it again to hide it. You type a password once.",
          "The eye button is a real button with a label that says what it does next, and the same words appear when you point at it.",
        ]} code="src/components/ui/password-input.tsx">
        <div className="flex w-64 flex-col gap-1.5"><Label htmlFor="password-hidden">Hidden</Label><PasswordInput id="password-hidden" defaultValue="violet tractor midnight harbour" /></div>
        <div className="flex w-64 flex-col gap-1.5"><Label htmlFor="password-shown">Shown</Label><PasswordInput id="password-shown" defaultValue="violet tractor midnight harbour" defaultShown /></div>
      </Block>
      <Block name="RegisterCard · account" use={[
          `On the dashboard at a web address, while no account is set up, the registration card also creates the account. Whoever opens the dashboard first creates it, registers this ${PRODUCT_NAME} and is logged in, all with Create account. The email address is also the login name.`,
          `In this example, the account was created but the registration couldn't be sent. Continue opens the dashboard, and the card doesn't appear again until the page is opened again.`,
        ]} code="src/lib/registration.ts ACCOUNT_WORDS · POST /api/signup, then POST /api/register">
        <div className="w-full">
          <RegisterCard account rules={registration} outcome={{ state: "not_sent", message: NOT_SENT }} onCreate={nothing} onContinue={nothing} initial={OWNER} focus={false} />
        </div>
      </Block>
      <Block name="LoginCard · LogOutButton" use={[
          "On the dashboard at a web address, the login page appears before every page until you log in with the account's email address and password. Then the page you opened appears. When the login ends, the login page appears again.",
          `If no account is set up but this ${PRODUCT_NAME} is already registered, the card asks only for the email address and a password. The password follows the same rules as on the server.`,
          `When a login fails, the card shows what ${PRODUCT_NAME} says, such as how long to wait, and keeps the form. Forgot password? shows how to set a new password on the server, for a forgotten password or an account that someone else set up. When logging in is off, the card says how to set the password again on the server and has no form.`,
          "Log out is at the end of the top bar on the dashboard at a web address. The local page has no login and no Log out.",
        ]} code="src/pages/login.tsx · GET and POST /api/login, POST /api/signup, POST /api/logout">
        <div className="grid w-full items-start gap-3 md:grid-cols-2">
          <LoginCard creating outcome={{ state: "refused", message: SHORT }} onLogIn={nothing} onCreate={nothing} focus={false} />
          <LoginCard outcome={{ state: "refused", message: INCORRECT }} onLogIn={nothing} reset={RESET} focus={false} forgotOpen />
          <LoginCard outcome={{ state: "shut", message: CLOSED }} onLogIn={nothing} focus={false} />
        </div>
        <LogOutButton onClick={nothing} />
      </Block>
      <Block name="AccountCard" use={[
          "On the dashboard at a web address, Settings shows the account's email address and lets you change the password. This browser stays logged in, and every other browser is logged out.",
          "The email address is changed on the server, with the command that sets a new password.",
        ]} code="src/pages/settings.tsx · GET /api/login email, POST /api/password">
        <div className="grid w-full items-start gap-3 md:grid-cols-2">
          <AccountCard email={OWNER.email} reset={RESET} outcome={{ state: "done" }} onChange={nothing} focus={false} />
          <AccountCard email={OWNER.email} reset={RESET} outcome={{ state: "refused", message: "Incorrect current password." }} onChange={nothing} focus={false} forgotOpen />
        </div>
      </Block>
    </>
  )
}
