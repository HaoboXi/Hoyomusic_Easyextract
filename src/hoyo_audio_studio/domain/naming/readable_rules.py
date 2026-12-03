"""Pure rules reused from the validated clean_bgm_names.py; no filesystem renames."""
import re

WORDS={
'mountain':'山地','beach':'海滩','newcity':'新城','oldtown':'旧城','centralpark':'中央公园','island':'岛屿','residentialzone':'住宅区','postoffice':'邮局','bank':'银行','jiudian':'酒店','jianshenfang':'健身房','xiashuidao':'下水道','weichuan':'未知地点','guichuan':'鬼船','weiyuanhuijiedao':'委员会街道','xingfuweiyuanhui':'幸福委员会','skybox':'天空背景','school':'学校','decipher':'解谜','jiemi':'解谜','huanjingbianhua':'环境变化','ruChang'.lower():'入场','duizhi':'对峙','duihua':'对话','find':'发现','celebrate':'庆祝','speech':'演讲','naichadian':'奶茶店','hanbaodian':'汉堡店','zoulang':'走廊','taopao':'逃跑','shatan':'沙滩','shuizuguan':'水族馆','dixiashi':'地下室','kaimuc'.lower():'开幕','kaimu':'开幕','meeting':'会面','enemy':'敌人','surfing':'冲浪','presurfing':'冲浪前奏','sandnight':'沙滩夜晚','zhujuezuomeng':'主角做梦','kaitoucg':'开场动画','riChang'.lower():'日常','huiyi':'回忆','ziyouhuodong':'自由活动','ziyouhuodongliubai':'自由活动留白','diyiciziyouhuodong':'首次自由活动','lastziyouhuodong':'最后自由活动','yibian':'异变','yibianhuanjing':'异变环境','yibianxiaoguo':'异变效果','dati':'答题','fly':'飞行','chessboard':'棋盘战','challengeland':'挑战场地','challengeground':'挑战场地','underground':'地下区域','line':'路线','grassland':'草地','alley':'巷道','monster':'怪物','normal':'普通','tutoriallevel':'教学场景','level':'剧情片段','menu':'菜单','login':'登录界面','charactercreation':'角色创建','formation':'编队','default':'默认','infinit Challenger'.replace(' ','').lower():'无限挑战','infinitechallenger':'无限挑战','delivery':'配送','common':'通用','start':'开始','final':'结束','ethereal':'空灵','nervous':'紧张','suspenseful':'悬疑','sinisterdangerous':'阴险与危险','nostalgic':'怀旧','neutral':'中性氛围','happy':'愉快','humorousfunny':'幽默','sad':'悲伤','leisurelyhumorous':'轻松幽默','lightheartedfunny':'轻快诙谐','calm':'平静','battlestart':'开战','preparation':'准备阶段'}

LETTERS='甲乙丙丁戊己庚辛壬癸'

def core_name(state,conditions):
 s=state;category=''
 m=re.match(r'^(Scene\d+|Story|Combat|Emotion|Menu|SmallTown|Gameplay|TutorialLevel)(?:_|$)',s)
 if not m:return '未命名音乐'
 root=m.group(1);s=s[m.end():]
 if root=='TutorialLevel':s='TutorialLevel_'+s
 if root=='Story' and re.match(r'CS_',s):return '过场剧情'
 # Remove technical identifiers, retain semantic tokens.
 toks=[];period=[];phase=[]
 for tok in s.split('_'):
  if not tok or tok.isdigit() or tok=='B':continue
  if re.fullmatch(r'(V|Act)\d+',tok,re.I):continue
  if re.fullmatch(r'P\d+',tok):
   stage={'P1':'第一阶段','P2':'第二阶段','P3':'第三阶段'}.get(tok,'阶段未明');phase.append(stage);continue
  tok=re.sub(r'\d+$','',tok)
  if not tok:continue
  if tok.lower()=='day':period.append('白天');continue
  if tok.lower()=='night':period.append('夜晚');continue
  if tok.upper()=='BOSS':toks.append('首领战');continue
  toks.append(WORDS.get(tok.lower(),tok))
 if root=='TutorialLevel':toks=[x for x in toks if x!='默认']
 if not toks:toks=['未命名场景' if root.startswith('Scene') else '未命名剧情' if root=='Story' else '未命名音乐']
 base='·'.join(toks)
 extras=phase+period
 for c in conditions:
  g=c.get('group_name','');v=c.get('state_name','')
  if g=='StateGroup_Scene_Weather':extras.append('天气未明' if not v else '未指定天气' if v=='None' else WORDS.get(v.lower(),v))
  if g=='StateGroup_Battle_PhaseSplit':extras.append(WORDS.get(v.lower(),v or '阶段未明'))
 if extras:base+='（'+'·'.join(dict.fromkeys(extras))+'）'
 return base
