import Sidebar, { MobileNav } from './Sidebar'
import CursorGlow from '../ui/CursorGlow'

interface Props {
  children: React.ReactNode
  onLogout: () => void
}

export default function Layout({ children, onLogout }: Props) {
  return (
    <div className="flex h-screen overflow-hidden bg-[#030712] grid-bg">
      <CursorGlow />
      <Sidebar onLogout={onLogout} />
      <main className="flex-1 overflow-y-auto relative z-10 min-w-0">
        <div className="p-4 md:p-6 pb-24 md:pb-6 max-w-[1600px] mx-auto">{children}</div>
      </main>
      <MobileNav />
    </div>
  )
}
