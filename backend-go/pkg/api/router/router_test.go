package router

import "github.com/gin-gonic/gin"

// serve is an engine with the routes add registers.
func serve(add func(r gin.IRoutes)) *gin.Engine {
	engine := New()
	add(engine)
	return engine
}
