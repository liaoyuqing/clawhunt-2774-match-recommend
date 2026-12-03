const app = getApp();

Page({
  data: { items: [], error: "", loaded: false },
  onLoad(query) {
    this.apiBase = wx.getStorageSync("apiBase") || app.globalData.apiBase;
    this.query = { companyId: query.companyId || "", demandId: query.demandId || "" };
    this.orgId = query.orgId || "";
    this.loadMessages();
  },
  onPullDownRefresh() {
    this.loadMessages();
    wx.stopPullDownRefresh();
  },
  buildUrl() {
    const parts = [];
    if (this.query.companyId) parts.push("company_id=" + this.query.companyId);
    if (this.query.demandId) parts.push("demand_id=" + this.query.demandId);
    return this.apiBase + "/api/mini/messages" + (parts.length ? "?" + parts.join("&") : "");
  },
  loadMessages() {
    const that = this;
    wx.request({
      url: that.buildUrl(),
      header: { "X-Org-Id": that.orgId },
      success(res) {
        const body = res.data || {};
        that.setData({ items: body.items || [], error: "", loaded: true });
      },
      fail(err) {
        that.setData({ error: String(err.errMsg || err), loaded: true });
      }
    });
  }
});
