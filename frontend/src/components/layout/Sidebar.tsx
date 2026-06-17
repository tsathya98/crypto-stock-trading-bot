import { NavLink } from 'react-router-dom'
import {
  LayoutDashboard, Settings, Activity,
  Newspaper, LogOut, CandlestickChart, Briefcase, Bot,
} from 'lucide-react'
import { cn } from '../../lib/utils'
import { useHealth } from '../../api'

export const NAV = [
  { to: '/dashboard', icon: LayoutDashboard,  label: 'Dashboard' },
  { to: '/agent',     icon: Bot,              label: 'Agent'     },
  { to: '/trade',     icon: CandlestickChart, label: 'Trade'     },
  { to: '/portfolio', icon: Briefcase,        label: 'Portfolio' },
  { to: '/news',      icon: Newspaper,        label: 'News'      },
  { to: '/config',    icon: Settings,         label: 'Config'    },
]

export default function Sidebar({ onLogout }: { onLogout: () => void }) {
  const { data: health } = useHealth()
  const online = health?.status === 'ok'

  return (
    <aside className="hidden md:flex w-56 flex-shrink-0 flex-col z-20 border-r border-white/[0.06] glass">
      {/* Logo */}
      <div className="p-5 border-b border-white/[0.06]">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-xl bg-accent/20 flex items-center justify-center ring-1 ring-accent/30">
            <Activity className="w-4 h-4 text-accent" />
          </div>
          <div>
            <p className="text-[13px] font-semibold text-white leading-tight">NSE Bot</p>
            <p className="text-[10px] text-muted leading-tight">Intraday v0.1</p>
          </div>
        </div>
      </div>

      {/* Navigation */}
      <nav className="flex-1 p-3 space-y-0.5">
        {NAV.map(({ to, icon: Icon, label }) => (
          <NavLink
            key={to}
            to={to}
            className={({ isActive }) =>
              cn(
                'flex items-center gap-3 px-3 py-2.5 rounded-xl text-[13px] font-medium transition-all duration-150 group',
                isActive
                  ? 'bg-accent/15 text-accent ring-1 ring-accent/20'
                  : 'text-muted hover:text-white hover:bg-white/[0.06]'
              )
            }
          >
            {({ isActive }) => (
              <>
                <Icon className={cn('w-4 h-4 transition-colors', isActive ? 'text-accent' : 'text-muted group-hover:text-slate-300')} />
                {label}
              </>
            )}
          </NavLink>
        ))}
      </nav>

      {/* Status footer */}
      <div className="p-4 border-t border-white/[0.06] space-y-3">
        <div className="flex items-center gap-2">
          <span
            className={cn(
              'w-1.5 h-1.5 rounded-full flex-shrink-0',
              online ? 'bg-profit animate-pulse-slow' : 'bg-loss'
            )}
          />
          <span className="text-[11px] text-muted">{online ? 'API connected' : 'API offline'}</span>
        </div>
        <button
          onClick={onLogout}
          className="flex items-center gap-2 text-[11px] text-muted hover:text-loss transition-colors"
        >
          <LogOut className="w-3.5 h-3.5" />
          Sign out
        </button>
      </div>
    </aside>
  )
}

export function MobileNav() {
  return (
    <nav className="md:hidden fixed bottom-0 inset-x-0 z-30 glass border-t border-white/[0.08] backdrop-blur-xl pb-[env(safe-area-inset-bottom)]">
      <div className="flex justify-around">
        {NAV.map(({ to, icon: Icon, label }) => (
          <NavLink
            key={to}
            to={to}
            className={({ isActive }) =>
              cn(
                'flex flex-col items-center gap-1 py-2.5 px-2 text-[9px] font-medium transition-colors min-w-0',
                isActive ? 'text-accent' : 'text-muted'
              )
            }
          >
            {({ isActive }) => (
              <>
                <Icon className={cn('w-[18px] h-[18px]', isActive && 'drop-shadow-[0_0_6px_rgba(59,130,246,0.6)]')} />
                <span className="truncate">{label}</span>
              </>
            )}
          </NavLink>
        ))}
      </div>
    </nav>
  )
}
