"""Input policy, shared by the desktop program and offline replay."""
from dataclasses import dataclass
from collections import deque

@dataclass
class Options:
    cast: bool = True
    hook: bool = True
    skill: bool = True
    skill_threshold: int = 4
    occlusion_assist: bool = False


class Controller:
    def __init__(self, now):
        self.ready_at = now
        self.first = True
        self.deadline = None
        self.clock_sample = None
        self.finishing_station = False
        self.idle_since = None
        self.after_cast = False
        self.skip_at = None
        self.fight_at = self.hook_at = -100.
        self.bite_latched = False
        self.cue_clear_since = None
        self.last_q = float('-inf')
        self.q_ack_at = float('-inf')
        self.had_buff = False
        self.skill_with_mouse = False
        self.reward_armed = False
        self.recasting = False
        self.fighting = False
        self.last_reward = False
        self.old_reward = False
        self.next_tap = None
        self.was_waiting = False
        self.previous = None
        self.fish_speed = self.circle_speed = 0.
        self.frame_period = 1/30
        self.turn_delay = .035
        self.turn_at = None
        self.switches=deque()
        self.travel_speed={False:165.,True:165.}
        self.hold = False
        self.hidden_anchor = None
        self.status = '正在定位'

    def resync(self, now):
        # Lose tracking history while obscured, but preserve the king cooldown.
        cooldown,last_q,q_ack,had_buff=self.skip_at,self.last_q,self.q_ack_at,self.had_buff
        advance,ready_at=self.reward_armed,self.ready_at
        recasting,next_tap=self.recasting,self.next_tap
        fighting,fight_at=self.fighting,self.fight_at
        final_deadline=self.deadline if self.finishing_station else None
        self.__init__(now)
        self.first=False
        self.after_cast=True
        self.skip_at,self.last_q=cooldown,last_q
        self.q_ack_at,self.had_buff=q_ack,had_buff
        self.reward_armed=advance
        self.recasting,self.next_tap=recasting,next_tap
        self.fighting,self.fight_at=fighting,fight_at
        if final_deadline is not None:
            self.deadline=final_deadline
            self.finishing_station=True
        self.ready_at=max(ready_at,now)

    def cast(self,t):
        self.reward_armed=False
        self.bite_latched=False
        self.cue_clear_since=None
        self.after_cast=True
        self.ready_at=t+.30
        return 'cast'

    def follow(self,fish,circle,sampled_at,now):
        previous=self.previous
        if previous is None or not 0<=sampled_at-previous[0]<.14:
            self.fish_speed=self.circle_speed=0.
            self.frame_period=1/30
            self.turn_at=None
            self.switches.clear()
            self.previous=(sampled_at,fish,circle)
        else:
            stamp,last_fish,last_circle=previous
            dt=sampled_at-stamp
            if dt>=.004 and (fish!=last_fish or circle!=last_circle):
                self.frame_period+=.2*(min(.060,dt)-self.frame_period)
                self.fish_speed=self.measured_speed(fish-last_fish,dt,self.fish_speed)
                self.circle_speed=self.measured_speed(circle-last_circle,dt,self.circle_speed)
                self.previous=(sampled_at,fish,circle)
                if (self.switches and sampled_at-self.switches[-1][0]>.14 and 327<circle<636
                        and self.circle_speed*(1 if self.hold else -1)>65):
                    speed=min(420.,abs(self.circle_speed))
                    self.travel_speed[self.hold]+=.18*(speed-self.travel_speed[self.hold])
                if self.turn_at is not None:
                    delay=sampled_at-self.turn_at
                    movement=(circle-last_circle)*(1 if self.hold else -1)
                    if movement>=2 and .004<delay<.16:
                        # The direction changed between two captured frames.
                        observed=max(.010,min(.085,delay-.5*dt))
                        self.turn_delay+=.25*(observed-self.turn_delay)
                        self.turn_at=None
                    elif delay>=.16:
                        self.turn_at=None

        # Repeated captures of one painted frame contain no new velocity
        # measurement. Fade the forecast if the entire HUD stops advancing.
        age=now-self.previous[0]
        freshness=max(0.,min(1.,(3*self.frame_period-age)/self.frame_period))
        horizon=min(.12,max(0.,age)+self.turn_delay+.5*self.frame_period)*freshness
        fish_lead=max(-36.,min(36.,self.fish_speed*(horizon+.015*freshness)))
        # Movement already commanded but not yet visible. A recent change of
        # button state reverses part of this displacement.
        start=now-horizon
        while len(self.switches)>1 and self.switches[1][0]<=start:
            self.switches.popleft()
        circle_lead=0.
        end=now
        for stamp,right in reversed(self.switches):
            begin=max(start,stamp)
            circle_lead+=(end-begin)*self.travel_speed[right]*(1 if right else -1)
            end=begin
        circle_lead+=(end-start)*self.circle_speed
        error=fish-circle+fish_lead-circle_lead
        if abs(error)>1.75:
            hold=error>0
            if hold!=self.hold:
                # Measure genuine reversals, when the ring was already moving.
                opposite=self.circle_speed*(1 if hold else -1)<-45
                self.turn_at=now if opposite else None
                self.hold=hold
        if not self.switches or self.switches[-1][1]!=self.hold:
            self.switches.append((now,self.hold))
        return 'hold' if self.hold else 'release'

    @staticmethod
    def measured_speed(delta,dt,previous):
        measured=max(-750.,min(750.,delta/dt))
        if abs(delta)>=2.5 and measured*previous<0:
            return measured
        weight=dt/(dt+.020)
        return previous+weight*(measured-previous)

    def step(self,r,t,opt,sampled_at=None):
        if not (opt.occlusion_assist and r.rail_visible and not r.bar and r.circle is not None):
            self.hidden_anchor=None
        first,self.first=self.first,False
        self.skill_with_mouse=False
        if r.focus is not None:
            if r.buff and not self.had_buff and t-self.last_q<2:
                self.q_ack_at=t
            self.had_buff=r.buff
        preceding_reward=self.last_reward
        if not r.bite:
            self.last_reward=r.reward
            if not r.reward or r.bar:
                self.old_reward=False
        self.status = '等待钓位操作恢复'
        if r.seconds is not None:
            end=t+r.seconds
            if self.clock_sample is not None and abs(end-self.clock_sample)<1.1:
                if self.deadline is None or abs(end-self.deadline)<2 or r.seconds<=2:
                    self.deadline=end+.8
                self.finishing_station=r.seconds<=1
            self.clock_sample=end
        if (r.zero or (self.finishing_station and r.seconds==0)
                or (self.deadline is not None and t>=self.deadline and not r.seconds)):
            self.status='本站倒计时已结束，选好补给后按空格开始下一站'
            return 'pause'
        if self.finishing_station and r.seconds is None:
            self.hold=False
            self.previous=None
            self.status='等待本站结算'
            return 'release'
        if not opt.cast or r.bar or r.rail_visible or r.bite:
            self.recasting=False
        if self.skip_at is not None:
            self.hold=False
            self.previous=None
            self.status='鱼王动画收竿中'
            if r.skip is not None and t-self.skip_at>=1.0:
                self.skip_at=t
                self.status='再次点击跳过鱼王动画'
                return 'skip'
            if t-self.skip_at<3 or r.skip is not None or r.skip_pending:
                return 'release'
            self.skip_at=None
            self.recasting=opt.cast
            self.next_tap=None
            self.bite_latched=self.was_waiting=self.old_reward=False
        if r.skip is not None and not r.bar:
            self.after_cast=True
            self.recasting=False
            self.fighting=False
            self.skip_at=t
            self.reward_armed=False
            self.hold=False
            self.previous=None
            self.idle_since=None
            self.status='跳过鱼王动画'
            return 'skip'
        # A missed fight/reward frame must not consume the next distinct cue.
        # Require a sustained clear HUD so a flicker cannot double-click a fish.
        if self.bite_latched and r.active and not (r.bite or r.reward or r.bar or r.rail_visible or self.fighting):
            if self.cue_clear_since is None:
                self.cue_clear_since=t
            elif t-self.cue_clear_since>=.30:
                self.bite_latched=False
        else:
            self.cue_clear_since=None
        if r.bite and not (r.bar or r.rail_visible):
            if self.fighting:
                self.bite_latched=False
                self.fighting=False
            self.hold=False
            self.previous=None
            self.recasting=False
            self.reward_armed=self.after_cast=self.was_waiting=True
            self.status='已点提竿，等咬钩提示消失' if opt.hook else '已看到咬钩，自动提竿已关闭'
            if opt.hook and not self.bite_latched:
                self.bite_latched=True
                self.hook_at=t
                self.old_reward=r.reward or (r.focus is None and preceding_reward)
                self.status='咬钩，单点提竿'
                return 'hook'
            return 'release'
        fight_gone=self.fighting and not (r.bar or r.rail_visible)
        if fight_gone and (r.bar_ended or r.reward or t-self.fight_at>=.07):
            self.fighting=False
        finished=r.bar_ended or (fight_gone and not self.fighting)
        if (opt.cast and not self.recasting and not (r.bar or r.rail_visible)
                and (finished or (self.reward_armed and r.reward and not self.old_reward))):
            self.recasting=True
            self.next_tap=None
            self.reward_armed=self.was_waiting=self.bite_latched=False
        if r.skip_pending:
            self.first=first
            self.hold=False
            self.previous=None
            self.status='确认鱼王动画'
            return 'release'
        if not (r.active or self.recasting):
            self.hold=False
            self.previous=None
            self.idle_since=None
            if first and opt.cast:
                return self.cast(t)
            return 'release'
        if first and opt.cast and not (r.waiting or r.bar or r.rail_visible or self.recasting):
            self.status='轻点抛竿'
            return self.cast(t)
        # A visible balance is sufficient. A newly confirmed skill gets a
        # short settling period; a persistent icon alone cannot lock out Q.
        retry=1.2 if r.waiting or r.idle or r.bar or self.recasting else 1.6
        if (opt.skill and r.focus is not None and r.focus>=opt.skill_threshold
                and t-max(self.last_q,self.q_ack_at)>=retry
                and not (self.bite_latched and self.old_reward and not r.waiting)
                and not (self.recasting and self.next_tap is None)):
            self.last_q=t
            tap_due=self.recasting and t>=self.next_tap
            tracking=r.bar or r.rail_visible or (self.previous and t-self.fight_at<.05)
            if tracking or tap_due:
                self.skill_with_mouse=True
            else:
                self.status='释放专注技能'
                return 'skill'
        if r.rail_visible or r.bar:
            self.fighting=self.reward_armed=self.after_cast=True
            self.was_waiting=self.bite_latched=True
        if r.rail_visible and not r.bar:
            self.status='搏鱼条仍在，重新定位鱼'
            if opt.occlusion_assist and r.circle is not None:
                if self.hidden_anchor is None:
                    last_fish=self.previous[1] if self.previous and t-self.fight_at<.14 else r.circle
                    self.hidden_anchor=max(342.,min(617.,last_fish))
                gap=self.hidden_anchor-r.circle
                if abs(gap)>4.:
                    self.hold=gap>0
                self.previous=None
                return 'hold' if self.hold else 'release'
            if t-self.fight_at>=.05:
                self.hold=False
                self.previous=None
            return 'hold' if self.hold else 'release'
        if r.bar:
            self.idle_since=None
            self.status='搏鱼中'
            self.fight_at=t
            if r.fish is None or r.circle is None:
                self.previous=None
                self.hold=False
                return 'release'
            return self.follow(r.fish,r.circle,t if sampled_at is None else sampled_at,t)
        if r.waiting and not self.recasting and not r.reward and not r.bite and self.previous and t-self.fight_at<.05:
            self.status='搏鱼中'
            return 'hold' if self.hold else 'release'
        self.hold=False
        self.previous=None
        if self.bite_latched and not self.recasting and self.old_reward:
            return 'release'
        if self.recasting:
            self.status='连续点左键，等待咬钩提示'
            if self.next_tap is None or t>=self.next_tap:
                initial=self.next_tap is None
                self.next_tap=t+.065
                return self.cast(t) if initial else 'recast_tap'
            return 'release'
        if r.waiting:
            self.after_cast=True
            self.idle_since=None
            self.status='等待咬钩'
            self.was_waiting=True
            return 'release'
        if self.was_waiting:
            self.was_waiting=False
            if not opt.cast and r.idle:
                self.bite_latched=False
            # A still-visible card belongs to the catch we already advanced.
            if not r.reward:
                self.ready_at=t+.25
        self.status='准备抛竿'
        if not first and self.after_cast and not r.idle:
            self.idle_since=None
            self.status='等待钓位操作恢复'
            return 'release'
        if self.idle_since is None:
            self.idle_since=t
        if t<self.ready_at or (not first and t-self.idle_since<.25):
            return 'release'
        if opt.cast:
            if r.idle:
                self.recasting=True
                self.next_tap=t+.065
            return self.cast(t)
        return 'release'
