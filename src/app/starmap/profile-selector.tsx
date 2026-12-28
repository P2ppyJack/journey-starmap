import { useStore } from '@nanostores/react'
import { useEffect, useMemo, useState } from 'react'

import { Button } from '@/components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Tip } from '@/components/ui/tooltip'
import { useI18n } from '@/i18n'
import { Check, ChevronDown, Users } from '@/lib/icons'
import { $profiles, $remoteAgents, normalizeProfileKey, profileLabel, refreshProfiles } from '@/store/profile'
import { $starmapSelectedProfiles, loadStarmapGraph, toggleStarmapProfile } from '@/store/starmap'
import type { ProfileInfo } from '@/types/hermes'

interface ProfileSelectorProps {
  /** Profile the gateway is currently on — the "primary" profile. */
  activeProfile: string
}

/** Checkbox selector for agents to include in the multi-profile star map.
 *  Lives in the upper-left corner of the starmap view. Always shown: agents on
 *  this machine are selectable; agents the roster lists on other machines are
 *  shown disabled with the reason, never silently left out. */
export function ProfileSelector({ activeProfile }: ProfileSelectorProps) {
  const { t } = useI18n()
  const profiles = useStore($profiles)
  const remoteAgents = useStore($remoteAgents)
  const selectedProfiles = useStore($starmapSelectedProfiles)
  const [open, setOpen] = useState(false)

  // Re-read the roster each time the list opens: the boot read can run before
  // the gateway socket is up, and agents come and go.
  const handleOpenChange = (next: boolean) => {
    setOpen(next)

    if (next) {
      void refreshProfiles()
    }
  }

  // Ensure profiles are loaded on mount
  useEffect(() => {
    if (profiles.length === 0) {
      void refreshProfiles()
    }
  }, [profiles.length])

  // Sort profiles: active first, then by name
  const sortedProfiles = useMemo(() => {
    const activeKey = normalizeProfileKey(activeProfile)
    return [...profiles].sort((a, b) => {
      const aActive = normalizeProfileKey(a.name) === activeKey
      const bActive = normalizeProfileKey(b.name) === activeKey
      if (aActive && !bActive) return -1
      if (!aActive && bActive) return 1
      return profileLabel(a).localeCompare(profileLabel(b))
    })
  }, [profiles, activeProfile])

  // On first load, initialize selection to the active profile if empty
  useEffect(() => {
    if (selectedProfiles.length === 0 && activeProfile) {
      toggleStarmapProfile(normalizeProfileKey(activeProfile), true)
    }
  }, [activeProfile, selectedProfiles.length])

  // Reload graph when selection changes
  useEffect(() => {
    if (selectedProfiles.length > 0) {
      void loadStarmapGraph(true)
    }
  }, [selectedProfiles])

  const handleToggle = (profile: ProfileInfo, enabled: boolean) => {
    toggleStarmapProfile(normalizeProfileKey(profile.name), enabled)
  }

  const handleSelectAll = () => {
    profiles.forEach(p => toggleStarmapProfile(normalizeProfileKey(p.name), true))
  }

  const handleSelectNone = () => {
    // Always keep at least the active profile selected
    profiles.forEach(p => {
      const key = normalizeProfileKey(p.name)
      if (key !== normalizeProfileKey(activeProfile)) {
        toggleStarmapProfile(key, false)
      }
    })
  }

  const selectedCount = selectedProfiles.length
  const label = selectedCount === 0
    ? t.starmap.profileNone
    : selectedCount === profiles.length && remoteAgents.length === 0
      ? t.starmap.profileAll
      : t.starmap.profileCount(selectedCount)

  return (
    <Popover onOpenChange={handleOpenChange} open={open}>
      <Tip label={t.starmap.profileSelectorHint}>
        <PopoverTrigger asChild>
          <Button
            className="gap-1.5 text-xs"
            size="sm"
            variant="ghost"
          >
            <Users className="size-3.5" />
            <span className="hidden sm:inline">{label}</span>
            <ChevronDown className="size-3" />
          </Button>
        </PopoverTrigger>
      </Tip>
      <PopoverContent
        align="start"
        className="w-64 p-1"
        side="bottom"
        sideOffset={4}
      >
        <div className="mb-1 flex items-center justify-between px-2 py-1">
          <span className="text-xs font-medium text-muted-foreground">
            {t.starmap.profileSelector}
          </span>
          <div className="flex gap-1">
            <button
              className="cursor-pointer text-[0.65rem] text-muted-foreground/70 hover:text-foreground"
              onClick={handleSelectAll}
              type="button"
            >
              All
            </button>
            <span className="text-muted-foreground/40">|</span>
            <button
              className="cursor-pointer text-[0.65rem] text-muted-foreground/70 hover:text-foreground"
              onClick={handleSelectNone}
              type="button"
            >
              None
            </button>
          </div>
        </div>
        <div className="max-h-72 overflow-y-auto">
          {remoteAgents.length > 0 && (
            <div className="px-2 pb-0.5 pt-1 text-[0.6rem] font-medium uppercase tracking-wide text-muted-foreground/60">
              {t.starmap.profileThisMachine}
            </div>
          )}
          {sortedProfiles.map(profile => {
            const key = normalizeProfileKey(profile.name)
            const isSelected = selectedProfiles.includes(key)
            const isActive = key === normalizeProfileKey(activeProfile)

            return (
              <button
                className="flex w-full cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-left text-xs hover:bg-(--ui-control-active-background)"
                key={key}
                onClick={() => handleToggle(profile, !isSelected)}
                type="button"
              >
                <div
                  className={`flex size-4 shrink-0 items-center justify-center rounded border ${
                    isSelected
                      ? 'border-primary bg-primary text-primary-foreground'
                      : 'border-muted-foreground/30'
                  }`}
                >
                  {isSelected && <Check className="size-3" />}
                </div>
                <span className="min-w-0 flex-1 truncate">
                  {profileLabel(profile)}
                  {isActive && (
                    <span className="ml-1 text-[0.6rem] text-muted-foreground/70">
                      (current)
                    </span>
                  )}
                </span>
                {profile.display_name && profile.display_name !== profile.name && (
                  <span className="shrink-0 text-[0.6rem] text-muted-foreground/50">
                    {profile.name}
                  </span>
                )}
              </button>
            )
          })}
          {remoteAgents.length > 0 && (
            <>
              <div className="px-2 pb-0.5 pt-2 text-[0.6rem] font-medium uppercase tracking-wide text-muted-foreground/60">
                {t.starmap.profileOtherMachines}
              </div>
              {remoteAgents.map(agent => (
                <div
                  aria-disabled="true"
                  className="flex w-full cursor-not-allowed items-center gap-2 rounded-md px-2 py-1.5 text-left text-xs text-muted-foreground/60"
                  key={`${agent.connectionId}/${agent.profile}`}
                  title={
                    agent.reachable === false
                      ? t.starmap.profileRemoteUnserved(agent.connectionLabel)
                      : t.starmap.profileRemoteReason(agent.connectionLabel)
                  }
                >
                  <div className="flex size-4 shrink-0 items-center justify-center rounded border border-dashed border-muted-foreground/25" />
                  <span className="min-w-0 flex-1 truncate">{agent.profile}</span>
                  <span className="shrink-0 text-[0.6rem] text-muted-foreground/50">{agent.connectionLabel}</span>
                </div>
              ))}
              <p className="px-2 pb-1 pt-1.5 text-[0.6rem] leading-snug text-muted-foreground/60">
                {t.starmap.profileRemoteFootnote}
              </p>
            </>
          )}
        </div>
      </PopoverContent>
    </Popover>
  )
}
