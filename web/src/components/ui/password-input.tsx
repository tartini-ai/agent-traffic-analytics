import * as React from "react"
import { Eye, EyeOff } from "lucide-react"
import { cn } from "cn"
import { Input } from "@/components/ui/input"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"

/** The words of the eye button, which say what a press does next. */
const SHOW = "Show password", HIDE = "Hide password"

/** Frosting (DESIGN.md §6): a password field with an eye button inside its right end, as every password field of the
 *  dashboard at a web address has one (sign-up, log-in, Settings' Change password). Hidden each time the field is drawn;
 *  a press shows what was typed, the next hides it again. The eye is a real button after the field in tab order, with an
 *  aria-label and aria-pressed that follow it and a tooltip of the same words; it never submits the form. NIST SP
 *  800-63B asks for a way to show a password while it is typed, so the field is typed once, never twice. */
function PasswordInput({ className, defaultShown = false, ...props }: Omit<React.ComponentProps<"input">, "type"> & {
  /** Shown when drawn: for the component overview. */
  defaultShown?: boolean
}) {
  const [shown, setShown] = React.useState(defaultShown)
  const label = shown ? HIDE : SHOW
  return (
    <div data-slot="password-input" className="relative w-full min-w-0">
      <Input type={shown ? "text" : "password"} className={cn("pr-11", className)} {...props} />
      <Tooltip>
        <TooltipTrigger asChild>
          <button type="button" aria-label={label} aria-pressed={shown} disabled={props.disabled}
            onClick={() => setShown((was) => !was)}
            className="absolute inset-y-0 right-0 flex w-10 items-center justify-center rounded-r-lg text-muted-foreground outline-none hover:text-foreground focus-visible:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50 disabled:pointer-events-none disabled:opacity-50 [&_svg]:size-4">
            {shown ? <EyeOff aria-hidden /> : <Eye aria-hidden />}
          </button>
        </TooltipTrigger>
        <TooltipContent>{label}</TooltipContent>
      </Tooltip>
    </div>
  )
}

export { PasswordInput }
