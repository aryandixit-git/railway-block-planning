import * as React from"react";
import {
 ClipboardList,
 LogOut,
 Route,
 ShieldCheck,
 TrainFront,
 Workflow,
 Activity,
 Server,
 Settings,
 LayoutDashboard,
 type LucideIcon,
} from"lucide-react";
import { NavLink } from"react-router-dom";
import { useAuth } from"@/lib/auth";
import { cn } from"@/lib/utils";

import { GuideDialog } from"./GuideDialog";
import { ThemeToggle } from"./ThemeToggle";

interface NavItem {
 to: string;
 label: string;
 icon: LucideIcon;
 desc: string;
}

const NAV: NavItem[] = [
 { to:"/network", label:"Dashboard Overview", icon: LayoutDashboard, desc:"Sections & blocks"},
 { to:"/planner", label:"Maintenance Backlog", icon: ClipboardList, desc:"Ranked backlog"},
 { to:"/traffic", label:"Traffic Analysis", icon: Route, desc:"Reroute & reschedule"},
 { to:"/optimization", label:"Optimization Solver", icon: Workflow, desc:"Run & simulate CP-SAT"},
 { to:"/what-if", label:"What-If Analysis", icon: Activity, desc:"Simulate emergencies"},
 { to:"/approvals", label:"Approval Workflow", icon: ShieldCheck, desc:"Sign-off & audit"},
];

export function Layout({ children }: { children: React.ReactNode }) {
 const { user, logout } = useAuth();

 return (
  <div className="bg-background text-on-surface antialiased flex h-screen overflow-hidden font-sans text-sm">
   {/* SideNavBar */}
   <nav className="fixed left-0 top-0 h-full w-[260px] bg-surface-container border-r border-outline-variant flex flex-col py-4 z-50">
    {/* Header */}
    <div className="px-6 pb-6 border-b border-outline-variant mb-4">
     <div className="flex items-center gap-3">
      <div className="w-8 h-8 rounded bg-primary-container flex items-center justify-center text-white">
       <TrainFront className="w-5 h-5 text-on-primary-container"/>
      </div>
      <div>
       <h1 className="font-sans text-2xl font-bold text-primary leading-tight tracking-tight">SAMANVAY</h1>
       <p className="text-[10px] text-on-surface-variant uppercase tracking-wider font-semibold">Unified Block Planning</p>
      </div>
     </div>
    </div>
    
    {/* Main Nav Tabs */}
    <div className="flex-1 overflow-y-auto px-3 space-y-1">
     {NAV.map((item) => (
      <NavLink
       key={item.to}
       to={item.to}
       className={({ isActive }) =>
        cn(
        "flex items-center gap-3 px-3 py-2 rounded-sm transition-all duration-100 group",
         isActive
          ?"text-primary bg-surface-container-high border-r-2 border-primary"
          :"text-on-surface-variant hover:bg-surface-container-highest hover:text-on-surface"
        )
       }
      >
       {() => (
        <>
         <item.icon className="w-5 h-5"/>
         <span className="font-medium text-sm">{item.label}</span>
        </>
       )}
      </NavLink>
     ))}
    </div>
    
    {/* Footer Nav */}
    <div className="px-3 pt-4 border-t border-outline-variant mt-auto space-y-1">
     <a className="flex items-center gap-3 px-3 py-2 rounded-sm text-on-surface-variant hover:bg-surface-container-highest hover:text-on-surface transition-colors cursor-pointer">
      <Server className="w-[18px] h-[18px]"/>
      <span className="text-sm">System Health</span>
     </a>
     {user ? (
       <a onClick={logout} className="flex items-center gap-3 px-3 py-2 rounded-sm text-on-surface-variant hover:bg-outline-variant/50 hover:text-safety-critical transition-colors cursor-pointer">
       <LogOut className="w-[18px] h-[18px]"/>
       <span className="text-sm">Sign Out ({user.username})</span>
       </a>
     ) : (
      <a className="flex items-center gap-3 px-3 py-2 rounded-sm text-on-surface-variant hover:bg-surface-container-highest hover:text-on-surface transition-colors cursor-pointer">
       <Settings className="w-[18px] h-[18px]"/>
       <span className="text-sm">Settings</span>
      </a>
     )}
    </div>
   </nav>

   {/* TopAppBar */}
   <header className="fixed top-0 right-0 w-[calc(100%-260px)] h-[64px] bg-surface border-b border-outline-variant flex justify-between items-center px-4 z-40">
    <div className="flex items-center gap-4">
     <span className="font-sans text-2xl font-extrabold text-primary tracking-tight">SAMANVAY</span>
     <div className="h-4 w-px bg-outline-variant mx-2"></div>
     <span className="text-on-surface-variant uppercase tracking-widest text-[10px] font-bold">Block Planning System</span>
    </div>
    <div className="flex items-center gap-2">
     <GuideDialog />
     <ThemeToggle />
    </div>
   </header>

   {/* Main Content Canvas */}
   <main className="ml-[260px] mt-[64px] w-full h-[calc(100vh-64px)] overflow-y-auto p-6 bg-background">
    <div className="max-w-[1440px] mx-auto">
     {children}
    </div>
   </main>
  </div>
 );
}
