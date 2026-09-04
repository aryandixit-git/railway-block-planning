import {
 Activity,
 ArrowRight,
 BookOpen,
 ClipboardList,
 FlaskConical,
 LayoutDashboard,
 ListOrdered,
 Route,
 ShieldCheck,
 Workflow,
 type LucideIcon,
} from"lucide-react";
import { useState } from"react";
import { Badge, type BadgeProps } from"./ui/badge";
import { Button } from"./ui/button";
import {
 Dialog,
 DialogContent,
 DialogDescription,
 DialogFooter,
 DialogHeader,
 DialogTitle,
} from"./ui/dialog";
import { DialogClose } from"./ui/dialog";

/*
  In-app usage guide, opened from the top bar next to the theme toggle.

  The workflow picture is themed markup rather than a bitmap: it stays sharp at any
  zoom, follows the light/dark tokens, and — because each stage names the nav page it
  happens on — it can't drift out of sync with the sidebar the way an exported image
  would. STAGES is the single source for both the flow rail and the detail cards.
*/

interface Stage {
 n: number;
 title: string;
 /** Shorter label for the flow rail, where horizontal space is tight. */
 short: string;
 icon: LucideIcon;
 /** Sidebar page this happens on, or a note for the steps with no page of their own. */
 where: string;
 what: string;
 tone: BadgeProps["tone"];
}

const STAGES: Stage[] = [
 {
  n: 1,
  title:"Collect the work",
  short:"Collect",
  icon: ClipboardList,
  where:"Maintenance Backlog",
  tone:"neutral",
  what:"Requests arrive from the three source systems — TMS (track), SMMS (signals), TDMS (traction). You can also raise one by hand.",
 },
 {
  n: 2,
  title:"Score the urgency",
  short:"Score",
  icon: ListOrdered,
  where:"Maintenance Backlog",
  tone:"amber",
  what:"The system computes each job's criticality from safety flags, overdue days and line load. The submitter can't set it, so nobody jumps the queue.",
 },
 {
  n: 3,
  title:"Read the network",
  short:"Network",
  icon: LayoutDashboard,
  where:"Dashboard Overview",
  tone:"rail",
  what:"Check which tracks are free and when, and which sections are single- or double-line — that decides what traffic options exist.",
 },
 {
  n: 4,
  title:"Settle the traffic",
  short:"Traffic",
  icon: Route,
  where:"Traffic Analysis",
  tone:"secondary",
  what:"Block by block the engine advises reroute (double-line only, if the parallel track is clear), reschedule to a free window, or proceed.",
 },
 {
  n: 5,
  title:"Optimize the plan",
  short:"Optimize",
  icon: Workflow,
  where:"Optimization Solver",
  tone:"rail",
  what:"CP-SAT packs the most valuable work into conflict-free windows, respecting crews, equipment and job compatibility. It solves in the background.",
 },
 {
  n: 6,
  title:"Prove it is better",
  short:"Simulate",
  icon: FlaskConical,
  where:"Optimization Solver",
  tone:"green",
  what:"A discrete-event simulation replays the plan against the do-nothing baseline, so the improvement is measured rather than asserted.",
 },
 {
  n: 7,
  title:"Stress-test it",
  short:"What-if",
  icon: Activity,
  where:"What-If Analysis",
  tone:"amber",
  what:"Inject an emergency and warm-start a re-solve to see how the plan bends — what moves, what gets added, what is dropped.",
 },
 {
  n: 8,
  title:"Approve & audit",
  short:"Approve",
  icon: ShieldCheck,
  where:"Approval Workflow",
  tone:"green",
  what:"A second pair of eyes signs off: the approver — who cannot run the optimizer — enters an MFA code bound to the plan's hash, so a stale plan can't slip through. Every action lands in a hash-chained log.",
 },
];

const ROLES: { role: string; can: string }[] = [
 { role:"Engineer", can:"Raise maintenance requests; read every page."},
 { role:"Planner", can:"Raise requests, run the optimizer and simulations."},
 { role:"Controller", can:"Raise requests, run the optimizer and simulations; act on traffic advice."},
 { role:"Approver", can:"Approvals only — the one role that can approve, reject or send a plan back, and only with MFA. It reads plans and the audit log but cannot raise requests or run the optimizer: separation of duties means nobody approves their own plan."},
 { role:"Auditor", can:"Read-only. Reads plans and verifies the audit chain."},
];

export function GuideDialog() {
 const [open, setOpen] = useState(false);

 return (
  <>
   <Button
    variant="outline"
    size="sm"
    onClick={() => setOpen(true)}
    className="border-outline-variant text-on-surface-variant hover:bg-surface-variant/50 hover:text-on-surface"
    title="How to use this console"
    aria-label="How to use this console"
   >
    <BookOpen className="h-4 w-4"/>
    {/* Label drops below sm: so the top bar never crowds; aria-label keeps the
        button announced either way. */}
    <span className="hidden sm:inline">Guide</span>
   </Button>

   <Dialog open={open} onOpenChange={setOpen}>
    <DialogContent className="max-h-[88vh] max-w-4xl overflow-y-auto">
     <DialogHeader>
      <p className="eyebrow">Getting started</p>
      <DialogTitle className="text-xl">How to use SAMANVAY</DialogTitle>
      <DialogDescription>
       Maintenance requests come in, the system ranks them by its own urgency score, an
       optimizer builds a conflict-free block plan around train traffic, and an approver
       signs it off against a tamper-evident record. Every stage below names the page it
       happens on.
      </DialogDescription>
     </DialogHeader>

     <div className="mb-5 flex flex-wrap gap-2">
      <Badge tone="rail">Decision-support only — a human always decides</Badge>
      <Badge tone="neutral">Never touches signalling or train control</Badge>
      <Badge tone="amber">All data is synthetic</Badge>
     </div>

     {/* Flow rail — the at-a-glance picture of the pipeline. */}
     <div className="rounded-2xl border border-outline-variant bg-surface p-4">
      <p className="eyebrow mb-3">The workflow, end to end</p>
      <ol className="flex flex-wrap items-center gap-y-2">
       {STAGES.map((s, i) => (
        <li key={s.n} className="flex items-center">
         <span className="inline-flex items-center gap-1.5 rounded-full border border-outline-variant bg-surface-container px-2.5 py-1 text-xs font-semibold text-on-surface">
          <span className="tabular text-on-surface-variant">{s.n}</span>
          <s.icon className="h-3.5 w-3.5 text-primary"/>
          {s.short}
         </span>
         {i < STAGES.length - 1 ? (
          <ArrowRight className="mx-1.5 h-3.5 w-3.5 shrink-0 text-on-surface-variant/60"aria-hidden />
         ) : null}
        </li>
       ))}
      </ol>
     </div>

     {/* Stage detail — same eight steps, expanded. */}
     <div className="mt-4 grid gap-3 sm:grid-cols-2">
      {STAGES.map((s) => (
       <div key={s.n} className="rounded-xl border border-outline-variant bg-surface p-3.5">
        <div className="flex items-center gap-2.5">
         <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-primary/10 text-primary">
          <s.icon className="h-4 w-4"/>
         </span>
         <p className="text-sm font-semibold text-on-surface">
          <span className="tabular text-on-surface-variant">{s.n}.</span> {s.title}
         </p>
        </div>
        <Badge tone={s.tone} className="mt-2.5">{s.where}</Badge>
        <p className="mt-2 text-[13px] leading-relaxed text-on-surface-variant">{s.what}</p>
       </div>
      ))}
     </div>

     {/* Who can do what — the buttons you see depend on your role. */}
     <div className="mt-6">
      <p className="eyebrow mb-2">What your role lets you do</p>
      <p className="mb-3 text-[13px] text-on-surface-variant">
       Everyone can read almost everything — it's a shared operating picture. Writing is split
       on purpose: the roles that build a plan cannot approve it, and the approver cannot build
       one. A control you lack rights for is disabled and says why, instead of hiding.
      </p>
      <div className="divide-y divide-outline-variant overflow-hidden rounded-xl border border-outline-variant bg-surface">
       {ROLES.map((r) => (
        <div key={r.role} className="flex flex-col gap-1 px-3.5 py-2.5 sm:flex-row sm:gap-4">
         <p className="w-24 shrink-0 text-sm font-semibold text-on-surface">{r.role}</p>
         <p className="text-[13px] leading-relaxed text-on-surface-variant">{r.can}</p>
        </div>
       ))}
      </div>
     </div>

     <div className="mt-5 rounded-xl border border-outline-variant bg-surface-container-high p-3.5">
      <p className="eyebrow mb-1.5">Demo sign-in</p>
      <p className="text-[13px] leading-relaxed text-on-surface-variant">
       <span className="tabular text-on-surface">
        planner1, engineer1, controller1, approver1, auditor1
       </span>{" "}
       — all with the seeded demo password. Sign in as{" "}
       <span className="tabular text-on-surface">planner1</span> to raise requests and run the
       optimizer, then switch to <span className="tabular text-on-surface">approver1</span> to
       sign the plan off — it needs a fresh code from its authenticator, and by design its
       optimizer and new-request buttons stay disabled. Fictional accounts on synthetic data,
       not real credentials.
      </p>
     </div>

     <DialogFooter>
      <DialogClose asChild>
       <Button variant="primary">Got it</Button>
      </DialogClose>
     </DialogFooter>
    </DialogContent>
   </Dialog>
  </>
 );
}
