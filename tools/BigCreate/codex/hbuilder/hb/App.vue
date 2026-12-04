<script>
export default {
  globalData: {
    adjustResult: null
  },
  onLaunch() {
    console.log('App Launch')
    this.globalData.adjustResult = null
  },
  onShow() {
    console.log('App Show')
  },
  onHide() {
    console.log('App Hide')
  }
}
</script>
<style>
/* 每个页面公共 CSS */
</style>
