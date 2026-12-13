<script setup lang="ts">
import { computed, ref } from 'vue'
import { Icon } from '@iconify/vue'
import { useAppearanceModels } from '../appearanceModels'
import { replyMotif } from '../../../../shared/outfits'
import { useUiAppearance } from '../../composables/useUiAppearance'
import { useSpeechBubblePref } from '../../composables/useSpeechBubblePref'
import { useResultCardPref } from '../../composables/useResultCardPref'
import type { PanelKind } from '../../../../shared/uiAppearance'
import { UI_APPEARANCE_DEFAULTS } from '../../../../shared/uiAppearance'
import UiRange from './UiRange.vue'
import ReplySurface from '../../components/ReplySurface.vue'
import ResultCard from '../../components/ResultCard.vue'
import UiScenePreview from './UiScenePreview.vue'
const ui=useUiAppearance(),{settings}=ui
const bubble=useSpeechBubblePref(),card=useResultCardPref()
const {role,current}=useAppearanceModels()
const motif=computed(()=>replyMotif(role,current.value))
const swatches=[
  {id:'auto',name:'随角色',color:''},
  {id:'pearl',name:'纯白',color:'#fff'},
  {id:'forest',name:'墨绿',color:'#506e62'},
  {id:'butter',name:'奶黄白',color:'#f4d799'},
  {id:'lily',name:'雾紫',color:'#aaa6eb'},
  {id:'cream',name:'粉蓝',color:'#ef9db9'},
] as const
const previewMode=ref<'scene'|'surface'>('scene')
const kind=ref<PanelKind>('speech'),previewNote=ref('仅预览 · 不播放或联网')
const replay=ref(0)
const directions=[{side:'left',title:'左侧'},{side:'top',title:'头顶'},{side:'right',title:'右侧'}] as const
const deliveries=[{id:'type',title:'逐字'},{id:'instant',title:'整句'}] as const
const text=ref(role==='hotaru'?'听，风吹过来了。今天也陪我弹一首曲子吧？':'收到信号啦！今天想听我唱什么？')
const tailSide=computed(()=>settings.value.speechSide==='top'?'bottom':settings.value.speechSide==='left'?'right':'left')
function pointTo(side:typeof settings.value.speechSide){
  if(settings.value.speechSide==='top' && side!=='top')settings.value.speech.edgeAvoidance=true
  settings.value.speechSide=side
  settings.value.speech.mode='bubble'
  settings.value.speech.comic=true
  if(!settings.value.speech.tail)settings.value.speech.tail=UI_APPEARANCE_DEFAULTS.speech.tail
  settings.value.speech.headAnchored=true
  replay.value++
}
const previewWidth=computed(()=>kind.value==='speech'?bubble.maxWidth.value+(settings.value.speech.comic&&settings.value.speech.mode==='bubble'&&settings.value.speechSide!=='top'?settings.value.speech.tail:0):kind.value==='source'&&settings.value.source.independent?settings.value.source.width:card.maxWidth.value)
const song=ref([{name:'Monody',artist:'TheFatRat / Laura Brehm',song_id:'36308916',availability:'api_unavailable' as const,availability_note:'桌宠通道暂不可播'}])
const sources=[{title:'来源卡外观示例：信息清晰，方便核验',url:'https://example.com/preview',snippet:'这是一段用于排版的示例摘要。来源卡可以设置独立的宽度、高度和字号，也可以选择摘要显示几行。预览中的链接不会被打开，不会发出联网请求。较长文字会按设置收拢，让重要信息更容易看清。',published_at:'2026-10-24T08:00:00+08:00'}]
const playback={backend:'netease_client' as const,song_id:'36308916',name:'Monody',artist:'TheFatRat',status:'paused' as const,playback_id:'ui-preview-only',can_stop:false as const}
function demo(action:string){previewNote.value=`预览：${action}，未执行真实操作。`}
function resetGroup(){
  if(kind.value==='speech'){bubble.reset();ui.reset('speech');pointTo('top')}
  else if(kind.value==='music'){card.reset();ui.reset('results')}
  else ui.reset('source')
}
function comicPreset():void {
  settings.value.speech.mode='bubble'
  settings.value.speech.comic=true;settings.value.speech.tail=14;settings.value.speech.border=1.8;settings.value.speech.bubbleStyle='soft';settings.value.speech.anchorY=-.2;settings.value.speech.radius=30;settings.value.speech.padding=24;settings.value.speech.fontSize=17;settings.value.speech.maxHeight=300;settings.value.gap=4;bubble.maxWidth.value=260;bubble.offsetX.value=0;bubble.offsetY.value=0
}
const presetError=ref(false)
async function modelFirstPreset():Promise<void>{
  presetError.value=false
  const height=Math.round(Math.min(820,screen.availHeight*.84)),width=Math.round(height*.71+40)
  try {
    await window.yuiro.setPetLayout({width,height,fillRatio:.96,xOffset:0,yOffset:.5},true)
  } catch(error) {
    presetError.value=true
    console.warn('[layout] 无法保存紧凑布局',error)
    return
  }
  comicPreset();settings.value.speech.headAnchored=true;settings.value.speech.anchorY=.14
  settings.value.speech.tail=UI_APPEARANCE_DEFAULTS.speech.tail;settings.value.speech.radius=26;settings.value.speech.fontSize=14;settings.value.speech.padding=10;settings.value.speech.lineHeight=1.5;settings.value.speech.maxHeight=220
  bubble.maxWidth.value=176;settings.value.speechSide='right';settings.value.gap=8
  card.maxWidth.value=206;card.offsetX.value=0;card.offsetY.value=0;card.side.value='left';settings.value.results.fontSize=11;settings.value.results.maxHeight=260;settings.value.results.compact=true
  settings.value.source.width=224;settings.value.source.fontSize=11;settings.value.source.maxHeight=240
}
function linePreset(dark:boolean):void {
  settings.value.speech.mode='line';settings.value.speech.lineRise=40;settings.value.speech.lineBend=.25;settings.value.speech.ink=dark?'#ffffff':'#252525';settings.value.speech.lineColor=settings.value.speech.ink;settings.value.speech.shadowColor=dark?'#000000':'#ffffff';settings.value.speech.fontSize=18;settings.value.speech.anchorY=-.3;settings.value.speech.lineWidth=1.2;bubble.maxWidth.value=250;bubble.offsetX.value=0;bubble.offsetY.value=0
}
</script>
<template>
  <div class="bubble detached-settings">
    <h3 class="bubble-title">气泡与卡片 <small class="pill">共享 · 即时生效</small></h3>
    <div class="ui-workbench">
      <aside class="ui-preview-pane" aria-label="实时预览" tabindex="0">
        <h4 class="pane-title">实时预览</h4>
        <div v-if="kind!=='source'" class="seg panel-tabs" role="group" aria-label="预览方式">
          <button class="seg-btn" :class="{on:previewMode==='scene'}" :aria-pressed="previewMode==='scene'" @click="previewMode='scene'">整体位置</button>
          <button class="seg-btn" :class="{on:previewMode==='surface'}" :aria-pressed="previewMode==='surface'" @click="previewMode='surface'">面板细节</button>
        </div>
        <div v-if="kind!=='source'&&previewMode==='scene'" class="model-preview"><UiScenePreview :text="text" :replay="replay" :show-music="kind==='music'" /></div>
    <div v-if="kind==='source'||previewMode==='surface'" class="preview-board" aria-label="安全外观预览">
      <div class="preview-panel" :style="{width:previewWidth+'px'}">
        <ReplySurface :motif="motif" v-if="kind==='speech'" :key="replay" :tail-side="tailSide" :text="text" :alpha="bubble.alpha.value" />
        <ResultCard :motif="motif" v-else detached :rect="null" :title="kind==='music'?'选歌与播放器预览':'联网来源预览'" :kind="kind==='music'?'song':'source'" :items="kind==='music'?song:sources" :playback="kind==='music'?playback:null" @pick="demo('选择条目')" @official="demo('打开歌曲页')" @client="demo('选择网易云客户端')" @control="demo('继续/暂停')" />
      </div>
    </div>
    <p v-if="kind!=='speech'" class="hint" role="status">{{ previewNote }}</p>
    <label v-if="kind==='speech'" class="preview-text">预览文字<textarea v-model="text" rows="2" aria-label="回复预览文字" /></label>
      </aside>
      <section class="ui-parameter-pane" aria-label="外观参数" tabindex="0">
        <h4 class="pane-title">调整参数</h4>
    <div class="seg panel-tabs" role="group" aria-label="自定义面板">
      <button class="seg-btn" :class="{on:kind==='speech'}" :aria-pressed="kind==='speech'" @click="kind='speech'">回复气泡</button>
      <button class="seg-btn" :class="{on:kind==='music'}" :aria-pressed="kind==='music'" @click="kind='music'">音乐与候选</button>
      <button class="seg-btn" :class="{on:kind==='source'}" :aria-pressed="kind==='source'" @click="kind='source'">联网来源</button>
    </div>
    <div class="swatches" role="group" aria-label="当前角色配色">
      <button v-for="swatch in swatches" :key="swatch.id" :aria-pressed="ui.choice.value===swatch.id"
        @click="ui.selectPalette(swatch.id)">
        <i v-if="swatch.color" :style="{background:swatch.color}"/>
        <svg v-else viewBox="0 0 20 20" aria-hidden="true" fill="currentColor">
          <path d="M8 2Q9 9 16 10Q9 11 8 18Q7 11 0 10Q7 9 8 2M16 0Q16.5 3.5 20 4Q16.5 4.5 16 8Q15.5 4.5 12 4Q15.5 3.5 16 0"/>
        </svg>
        {{ swatch.name }}
      </button>
    </div>
    <div class="row-between"><strong>{{ kind==='speech'?'回复气泡':kind==='music'?'音乐与候选卡':'联网来源卡' }}设置</strong><button class="btn" @click="resetGroup">恢复本组默认</button></div>
    <template v-if="kind==='speech'">
      <div class="locations" role="group" aria-label="回复位置">
        <button v-for="option in directions" :key="option.side" class="location" :aria-pressed="settings.speechSide===option.side&&settings.speech.mode==='bubble'" @click="pointTo(option.side)">
          <svg viewBox="0 0 64 44" aria-hidden="true">
            <g :transform="option.side==='left'?'translate(64) scale(-1 1)':undefined">
              <g :transform="option.side==='top'?'translate(32 32)':'translate(15 29)'">
                <path d="M-10 5V-1a10 10 0 0 1 20 0v6Q0 14-10 5Z" fill="var(--accent-soft)" stroke="currentColor" stroke-width="1.65"/>
                <path d="M-4 0v2m8-2v2" stroke="currentColor" stroke-linecap="round" stroke-width="2.6"/>
              </g>
              <path :d="option.side==='top'?'M19 1h26a6 6 0 0 1 6 6v3a6 6 0 0 1-6 6H35l-3 4-3-4H19a6 6 0 0 1-6-6V7a6 6 0 0 1 6-6Z':'M33 6h20a7 7 0 0 1 7 7v5a7 7 0 0 1-7 7H33l-9 3 3-7V13a7 7 0 0 1 6-7Z'" fill="currentColor"/>
              <circle v-for="n in 3" :key="n" :cx="(option.side==='top'?20:31)+6*n" :cy="option.side==='top'?8.5:15.5" r="1.45" fill="var(--card)"/>
            </g>
          </svg>
          {{option.title}}
        </button>
      </div>
      <div class="delivery row-between">
        <div class="seg panel-tabs" role="group" aria-label="文字出现方式">
          <button v-for="mode in deliveries" :key="mode.id" class="seg-btn" :class="{on:settings.speech.delivery===mode.id}" :aria-pressed="settings.speech.delivery===mode.id" @click="settings.speech.delivery=mode.id;replay++">{{mode.title}}</button>
        </div>
        <button class="replay" aria-label="重播气泡" @click="replay++"><Icon icon="solar:restart-linear" width="15"/> 重播</button>
      </div>
      <UiRange v-if="settings.speech.delivery==='type'" v-model="settings.speech.speed" label="出字速度" :min="8" :max="60" unit=" 字/秒" />
      <label v-if="settings.speechSide!=='top'||settings.speech.mode==='line'" class="check"><input v-model="settings.speech.edgeAvoidance" type="checkbox" /> 屏幕边缘自动换侧</label>
      <UiRange v-model="bubble.maxWidth.value" label="最大宽度" :min="100" :max="720" unit=" px" />
      <UiRange v-model="settings.speech.fontSize" label="字号" :min="10" :max="36" unit=" px" />
      <label class="ui-choice">对白表现<select v-model="settings.speech.mode" aria-label="对白表现"><option value="bubble">对话气泡</option><option value="line">引线字幕</option></select></label>
      <template v-if="settings.speech.mode==='line'">
        <div><button class="btn" @click="linePreset(true)">深色桌面</button> <button class="btn" @click="linePreset(false)">浅色桌面</button></div>
        <label class="ui-choice">字幕方向<select v-model="settings.speechSide"><option value="left">左侧</option><option value="right">右侧</option><option v-if="settings.speechSide==='top'" value="top">默认右侧</option></select></label>
      </template>
      <details v-else>
        <summary>轮廓与装饰</summary>
        <label class="ui-choice">笔触<select v-model="settings.speech.bubbleStyle"><option value="soft">柔白双描边</option><option value="ink">漫画墨线</option></select></label>
        <label class="check"><input v-model="settings.speech.ornaments" type="checkbox" /> 角色纹样</label>
        <UiRange v-if="settings.speech.ornaments" v-model="settings.speech.ornamentAlpha" label="纹样不透明度" :min="0" :max="1" :step=".05" />
        <label class="check"><input v-model="settings.speech.comic" type="checkbox" /> 气泡尖角</label>
        <UiRange v-if="settings.speech.comic" v-model="settings.speech.tail" label="尖角长度" :min="0" :max="120" unit=" px" />
        <UiRange v-model="settings.speech.border" label="描边" :min="0" :max="4" :step=".5" unit=" px" />
        <UiRange v-model="settings.speech.radius" label="圆角" :min="0" :max="100" unit=" px" />
        <UiRange v-model="bubble.alpha.value" label="不透明度" :min=".05" :max="1" :step=".02" />
        <button class="btn" @click="comicPreset">漫画预设</button>
      </details>
      <details><summary>文字与排版</summary>
      <label class="ui-choice">字形<select v-model="settings.speech.font"><option value="system">系统黑体</option><option value="serif">宋体 / 衬线</option><option value="hand">楷体 / 手写感</option><option value="mono">等宽</option></select></label>
      <label class="ui-choice">对齐<select v-model="settings.speech.align"><option value="left">左对齐</option><option value="center">居中</option><option value="right">右对齐</option></select></label>
      <UiRange v-model="settings.speech.weight" label="字重" :min="300" :max="800" :step="100" />
      <UiRange v-model="settings.speech.tracking" label="字间距" :min="-.5" :max="6" :step=".1" unit=" px" />
      <UiRange v-model="settings.speech.paragraphGap" label="段间距" :min=".1" :max="2" :step=".05" unit=" em" />
      <label class="ui-choice">文字颜色<input v-model="settings.speech.ink" type="color" @input="settings.speech.customInk=true" /></label>
      <label v-if="settings.speech.mode==='bubble'" class="check"><input v-model="settings.speech.customInk" type="checkbox" /> 气泡也使用自选文字色</label>
      <UiRange v-model="settings.speech.lineHeight" label="行距" :min="1" :max="2.5" :step=".05" />
      <UiRange v-model="settings.speech.padding" label="内边距" :min="4" :max="48" unit=" px" />
      </details>
      <template v-if="settings.speech.mode==='line'">
        <label class="ui-choice">曲线颜色<input v-model="settings.speech.lineColor" type="color" /></label>
        <UiRange v-model="settings.speech.lineRise" label="曲线距离（文字高于嘴部）" :min="0" :max="240" unit=" px" />
        <UiRange v-model="settings.speech.lineBend" label="曲线弯曲程度" :min="0" :max=".8" :step=".01" />
        <UiRange v-model="settings.speech.lineWidth" label="曲线粗细" :min=".5" :max="4" :step=".1" unit=" px" />
        <label class="ui-choice">文字阴影颜色<input v-model="settings.speech.shadowColor" type="color" /></label>
        <UiRange v-model="settings.speech.shadowSize" label="文字柔和阴影" :min="0" :max="5" :step=".25" unit=" px" />
        <label class="check"><input v-model="settings.speech.calibratedMouth" type="checkbox" /> 使用角色嘴部标定</label>
        <template v-if="!settings.speech.calibratedMouth">
        <UiRange v-model="settings.speech.mouthX" label="嘴部附近的侧向锚点" :min=".5" :max=".95" :step=".01" />
        <UiRange v-model="settings.speech.mouthY" label="嘴部附近的高度锚点" :min=".02" :max=".4" :step=".01" />
        </template>
      </template>
      <details><summary>位置与高度</summary>
      <template v-if="settings.speechSide!=='top'&&settings.speech.mode==='bubble'">
        <label class="check"><input v-model="settings.speech.headAnchored" type="checkbox" /> 尖角跟随嘴部</label>
        <UiRange v-if="!settings.speech.headAnchored" v-model="settings.speech.anchorY" label="说话高度" :min="-.8" :max="1.2" :step=".02" />
      </template>
      <UiRange v-model="settings.speech.maxHeight" label="回复最大高度" :min="80" :max="900" unit=" px" />
      <UiRange v-model="bubble.offsetX.value" label="回复左右微调" :min="-1000" :max="1000" unit=" px" />
      <UiRange v-model="bubble.offsetY.value" label="回复上下微调" :min="-1000" :max="1000" unit=" px" />
      </details>
    </template>
    <template v-else-if="kind==='music'">
      <label class="ui-choice">优先出现位置<select v-model="card.side.value" aria-label="结果卡优先侧"><option value="left">模型左侧</option><option value="right">模型右侧</option></select></label>
      <UiRange v-model="card.maxWidth.value" label="结果卡宽度" :min="120" :max="420" unit=" px" />
      <UiRange v-model="settings.results.maxHeight" label="结果卡最大高度" :min="160" :max="440" unit=" px" />
      <UiRange v-model="settings.results.fontSize" label="结果卡字号" :min="11" :max="20" unit=" px" />
      <UiRange v-model="settings.results.lineHeight" label="结果卡行距" :min="1.2" :max="2" :step=".05" />
      <UiRange v-model="settings.results.radius" label="结果卡圆角" :min="0" :max="32" unit=" px" />
      <UiRange v-model="settings.results.padding" label="结果卡内边距" :min="8" :max="24" unit=" px" />
      <UiRange v-model="card.alpha.value" label="结果卡不透明度" :min=".3" :max="1" :step=".02" />
      <UiRange v-model="card.offsetX.value" label="结果卡左右微调" :min="-400" :max="400" unit=" px" />
      <UiRange v-model="card.offsetY.value" label="结果卡上下微调" :min="-400" :max="400" unit=" px" />
      <label class="ui-choice">点歌确认
        <select v-model="card.autoplay.value">
          <option value="review">先看候选（默认）</option>
          <option value="exact">唯一精确匹配时自动播放</option>
          <option value="ranked">优先精确匹配，否则播放客户端首选</option>
        </select>
      </label>
      <p class="hint">适用于明确点歌或「/播放 歌名」。单纯搜歌和日推照常展示候选。</p>
      <UiRange v-model="settings.results.seconds" label="候选卡停留时间（0 为手动收起）" :min="0" :max="120" unit=" 秒" />
      <label class="check"><input v-model="settings.results.compact" type="checkbox" /> 紧凑条目间距</label>
      <label class="check"><input v-model="settings.results.showAvailableNote" type="checkbox" /> 显示客户端权益说明</label>
      <label class="check"><input v-model="settings.results.showOfficialPage" type="checkbox" /> 显示“打开官方歌曲页”</label>
      <p class="hint">选歌仅使用网易云客户端，API 可播标志不代表客户端权益。正在使用官方播放器时，控制卡不按候选时长自动消失。</p>
    </template>
    <template v-else>
      <label class="check"><input v-model="settings.source.independent" type="checkbox" /> 来源卡使用独立宽度、字号与高度</label>
      <p class="hint">关闭时沿用音乐卡片尺寸与字号。</p>
      <template v-if="settings.source.independent">
        <UiRange v-model="settings.source.width" label="来源卡宽度" :min="160" :max="420" unit=" px" />
        <UiRange v-model="settings.source.maxHeight" label="来源卡最大高度" :min="160" :max="440" unit=" px" />
        <UiRange v-model="settings.source.fontSize" label="来源卡字号" :min="11" :max="20" unit=" px" />
      </template>
      <UiRange v-model="settings.source.summaryLines" label="来源摘要行数" :min="1" :max="8" />
      <UiRange v-model="settings.source.seconds" label="来源卡停留时间（0 为手动收起）" :min="0" :max="120" unit=" 秒" />
      <label class="check"><input v-model="settings.source.showDate" type="checkbox" /> 显示发布时间（无日期时说明未知）</label>
    </template>
    <details>
      <summary>共用外观与窗口留白</summary>
      <label class="ui-choice">面板主题
        <select v-model="settings.theme" aria-label="面板主题"><option value="light">日间</option><option value="dark">夜间</option><option value="auto">跟随桌宠主题</option></select>
      </label>
      <UiRange v-model="settings.gap" label="与模型和其他面板的留白" :min="4" :max="48" unit=" px" />
      <button class="btn" title="同时调整模型窗口、对白和选歌卡尺寸" @click="modelFirstPreset">应用紧凑桌面布局</button>
      <span v-if="presetError" role="alert">布局保存失败</span>
      <button class="btn" @click="ui.reset('general')">恢复共用外观默认值</button>
    </details>
    <details><summary>悬停菜单</summary>
      <UiRange v-model="settings.island.size" label="功能岛按钮大小" :min="28" :max="80" unit=" px" />
      <UiRange v-model="settings.island.distance" label="功能岛横向展开距离" :min="12" :max="180" unit=" px" />
      <UiRange v-model="settings.island.gap" label="功能岛纵向间距" :min="32" :max="120" unit=" px" />
      <UiRange v-model="settings.island.alpha" label="功能岛底色不透明度" :min=".05" :max="1" :step=".05" />
      <UiRange v-model="settings.island.radius" label="功能岛圆角比例" :min="0" :max="50" unit=" %" />
      <UiRange v-model="settings.island.offsetY" label="功能岛上下微调" :min="-200" :max="200" unit=" px" />
      <UiRange v-model="settings.island.duration" label="功能岛展开动画时长" :min="0" :max="600" unit=" ms" />
      <button class="btn" @click="settings.island={...UI_APPEARANCE_DEFAULTS.island}">恢复功能岛默认</button>
    </details>
      </section>
    </div>
  </div>
</template>
<style scoped>
.detached-settings{--line:var(--border);--surface:var(--input);container-type:inline-size;width:100%;max-width:none;min-width:0}
.ui-workbench{display:grid;grid-template-columns:minmax(0,1fr);gap:20px;margin-top:16px}
.ui-preview-pane,.ui-parameter-pane{min-width:0;box-sizing:border-box}
.ui-preview-pane{background:var(--card-head);border:1px solid var(--border-soft);border-radius:16px;padding:14px}
.pane-title{margin:0 0 12px;font-size:13px;font-weight:600;color:var(--text-soft)}
.ui-parameter-pane{padding:4px 10px 12px 2px}
.ui-parameter-pane .ui-choice select{min-width:0;max-width:65%}
.ui-parameter-pane:focus-visible,.ui-preview-pane:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.model-preview :deep(.ui-scene){height:clamp(260px,calc(100vh - 430px),420px)}
@container(min-width:640px){
 .ui-workbench{grid-template-columns:minmax(0,1.1fr) minmax(280px,.9fr);height:clamp(350px,calc(100vh - 216px),770px);align-items:stretch}
 .ui-preview-pane,.ui-parameter-pane{overflow-y:auto;overscroll-behavior:contain;scrollbar-width:thin;scrollbar-color:var(--border) transparent}
}

.panel-tabs{gap:4px;padding:4px;border:1px solid var(--border);border-radius:12px;background:var(--card-head)}
.panel-tabs .seg-btn{border:0;border-radius:8px;background:transparent;color:var(--text-soft);font:inherit;font-size:13px;padding:8px 12px;cursor:pointer}
.panel-tabs .seg-btn:hover{background:var(--accent-soft)}
.panel-tabs .seg-btn.on{background:var(--card);color:var(--text);box-shadow:var(--shadow-soft)}
.panel-tabs .seg-btn:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.detached-settings details{border-bottom:1px solid var(--line);padding-bottom:14px;margin-bottom:16px}.detached-settings summary{cursor:pointer;font-weight:600;margin-bottom:12px}.ui-choice{display:flex;justify-content:space-between;gap:12px;align-items:center;margin:14px 0;font-size:13px}.ui-choice select{max-width:220px;padding:6px;border:1px solid var(--line);border-radius:8px;color:inherit;background:var(--surface)}.panel-tabs{display:flex;flex-wrap:wrap;margin:12px 0}.preview-board{overflow:auto;max-height:470px;min-height:100px;display:flex;justify-content:center;padding:18px 8px;border-radius:12px;background:radial-gradient(var(--border) 1px,transparent 1.2px) 0/12px 12px,var(--accent-soft)}.preview-panel{flex-shrink:0;max-width:100%}.preview-text{display:block;margin:10px 0 18px;font-size:12px}.preview-text textarea{display:block;width:100%;box-sizing:border-box;resize:vertical;border:1px solid var(--line);border-radius:8px;padding:8px;color:inherit;background:var(--surface)}.check{display:block;font-size:13px;margin:12px 0}.check input{margin-right:6px;accent-color:var(--accent)}
.bubble-title { display:flex; align-items:center; gap:10px }
.ui-parameter-pane .panel-tabs { display:grid; grid-template-columns:1fr 1.3fr 1fr }
.panel-tabs .seg-btn { font-size:12px; padding:8px 4px }
.ui-parameter-pane details { margin-top:15px }
.ui-parameter-pane .row-between { display:flex; align-items:center; justify-content:space-between; gap:10px }
.ui-parameter-pane .row-between strong { font-size:13px }
.ui-parameter-pane .btn { font-size:12px; padding:6px 10px }
@container(max-width:639px){
  .ui-preview-pane { max-height:320px; overflow:auto }
}
.swatches{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:3px;margin:0 0 16px}
.swatches button{padding:3px 0;display:grid;justify-items:center;gap:6px;align-content:center;min-height:54px;border:1px solid transparent;border-radius:12px;background:none;color:var(--text-soft);font:inherit;font-size:12px;cursor:pointer;transition:background .18s,border-color .18s}
.swatches i,.swatches svg{height:16px;width:16px}
.swatches i{border-radius:50%;box-shadow:inset 0 0 0 1px #242d4224,0 1px 2px #25385812;transition:transform .2s}
.swatches button:hover{background:var(--card-head)}
.swatches button:hover i{transform:scale(1.12)}
.swatches button[aria-pressed=true]{color:var(--accent);background:var(--accent-soft);border-color:color-mix(in srgb,var(--accent) 40%,transparent)}
.locations{display:grid;grid-template-columns:repeat(3,1fr);gap:7px;margin:14px 0 2px}
.location,.replay{display:flex;align-items:center;justify-content:center;gap:5px;font:inherit;font-size:12px;cursor:pointer}
.location{padding:8px 0;flex-direction:column;border-radius:13px;color:var(--muted);border:1px solid var(--border-soft);background:var(--card);transition:background .22s,color .22s,border-color .22s}
.location svg{width:45px;transition:transform .25s var(--ease)}
.location[aria-pressed=true],.location:hover{background:var(--accent-soft);color:var(--accent);border-color:color-mix(in srgb,var(--accent) 55%,transparent)}
.location:hover svg{transform:translateY(-2px)}
.delivery .panel-tabs{grid-template-columns:repeat(2,55px);margin-bottom:0}
.replay{background:transparent;color:var(--accent);border:none;margin-top:12px;padding:7px}
.preview-panel :deep(.reply-frame){margin:auto}
</style>
